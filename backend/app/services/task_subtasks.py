"""Subtasks: the smaller steps that make up a task, as a checklist.

Where they come from: a template task lists its subtasks (plain titles);
project generation copies them onto the draft project task, and activation
turns them into `TaskSubtask` rows on the live task. A running project can
add, rename, reorder and remove them.

Who:
- Shape the checklist (add / rename / reorder / remove): Admin, Super Admin,
  or the project's PM or Supervisor - the same people who plan the work.
- Tick a subtask off (or reopen it): those, plus any internal team member on
  the project - whoever is doing the work.

Rules that keep the plan consistent:
- A cancelled task's checklist is frozen; a completed task's too, so a
  finished task can never be left with an open step.
- `open_subtasks` is what the lifecycle checks before a task is submitted
  or completed: every subtask must be done first.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.execution_models import Task, TaskSubtask
from app.models import EmployeeProfile, User, UserRole
from app.project_models import V2AuditEvent, V2Project, V2ProjectMembership, V2ProjectTask
from app.template_task_mutation_schemas import MAX_SUBTASK_LENGTH, MAX_SUBTASKS

PLANNERS = {"project_manager", "site_supervisor"}
FROZEN = {"completed", "cancelled"}


def project_roles(db: Session, project_id: uuid.UUID, actor: User) -> set[str]:
    """The actor's active roles on the project (empty for non-members)."""
    employee = db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == actor.id))
    if not employee:
        return set()
    return set(db.scalars(select(V2ProjectMembership.project_role).where(
        V2ProjectMembership.project_id == project_id,
        V2ProjectMembership.employee_id == employee.id,
        V2ProjectMembership.ends_at.is_(None),
    )))


def open_subtasks(db: Session, task_id: uuid.UUID) -> list[TaskSubtask]:
    return list(db.scalars(
        select(TaskSubtask).where(TaskSubtask.task_id == task_id, TaskSubtask.done_at.is_(None)).order_by(TaskSubtask.sequence_no)
    ).all())


def subtask_counts(db: Session, project_id: uuid.UUID) -> dict[uuid.UUID, tuple[int, int]]:
    """task id -> (done, total), for every task on the project with subtasks."""
    rows = db.execute(
        select(TaskSubtask.task_id, func.count(TaskSubtask.id), func.count(TaskSubtask.done_at))
        .where(TaskSubtask.project_id == project_id)
        .group_by(TaskSubtask.task_id)
    ).all()
    return {task_id: (done, total) for task_id, total, done in rows}


def copy_draft_subtasks_to_live_tasks(db: Session, project_tasks: list[V2ProjectTask], task_by_project_task_id: dict[uuid.UUID, Task]) -> None:
    """At activation: each draft task's subtask titles become live rows."""
    for project_task in project_tasks:
        live = task_by_project_task_id.get(project_task.id)
        for index, title in enumerate(project_task.subtasks or [], start=1):
            db.add(TaskSubtask(project_id=live.project_id, task_id=live.id, sequence_no=index, title=title,
                               created_from_template=project_task.source_type == "template"))


def add_subtasks_to_new_task(db: Session, task: Task, titles: list[str], actor: User) -> None:
    for index, title in enumerate(titles, start=1):
        db.add(TaskSubtask(project_id=task.project_id, task_id=task.id, sequence_no=index, title=title, created_by=actor.id))


def subtask_json(row: TaskSubtask, names: dict[uuid.UUID, str] | None = None) -> dict:
    return {
        "id": str(row.id), "task_id": str(row.task_id), "sequence_no": row.sequence_no, "title": row.title,
        "done": row.done_at is not None, "done_at": row.done_at.isoformat() if row.done_at else None,
        "done_by_name": (names or {}).get(row.done_by) if row.done_by else None,
        "from_template": row.created_from_template,
    }


def _clean_title(value: str | None) -> str:
    title = (value or "").strip()
    if not title:
        raise HTTPException(422, "A subtask needs a title.")
    if len(title) > MAX_SUBTASK_LENGTH:
        raise HTTPException(422, f"A subtask can be at most {MAX_SUBTASK_LENGTH} characters.")
    return title


class TaskSubtaskService:
    def __init__(self, db: Session):
        self.db = db

    # ---- access -----------------------------------------------------------

    def _roles(self, project_id: uuid.UUID, actor: User) -> set[str]:
        return project_roles(self.db, project_id, actor)

    def _is_admin(self, actor: User) -> bool:
        return actor.role in (UserRole.super_admin, UserRole.admin)

    def _load(self, project_id: uuid.UUID, task_id: uuid.UUID, actor: User, *, plan: bool) -> tuple[V2Project, Task]:
        project = self.db.get(V2Project, project_id)
        if not project:
            raise HTTPException(404, "Project not found.")
        roles = set() if self._is_admin(actor) else self._roles(project.id, actor)
        if not self._is_admin(actor) and not roles:
            raise HTTPException(403, "You do not have access to this project.")
        if plan and not self._is_admin(actor) and not roles & PLANNERS:
            raise HTTPException(403, "Only Admin, or this project's PM or Supervisor, can change a task's subtasks.")
        task = self.db.scalar(select(Task).where(Task.id == task_id, Task.project_id == project.id).with_for_update())
        if not task:
            raise HTTPException(404, "Task not found.")
        if task.lifecycle_status in FROZEN:
            raise HTTPException(409, f"This task is {task.lifecycle_status}, so its subtasks can't change.")
        return project, task

    def _subtask(self, task: Task, subtask_id: uuid.UUID) -> TaskSubtask:
        row = self.db.scalar(select(TaskSubtask).where(TaskSubtask.id == subtask_id, TaskSubtask.task_id == task.id))
        if not row:
            raise HTTPException(404, "Subtask not found.")
        return row

    def _rows(self, task_id: uuid.UUID) -> list[TaskSubtask]:
        return list(self.db.scalars(select(TaskSubtask).where(TaskSubtask.task_id == task_id).order_by(TaskSubtask.sequence_no, TaskSubtask.created_at)).all())

    _REASONS = {
        "TASK_SUBTASKS_ADDED": "Subtasks added.", "TASK_SUBTASK_RENAMED": "Subtask renamed.", "TASK_SUBTASK_REMOVED": "Subtask removed.",
        "TASK_SUBTASK_DONE": "Subtask done.", "TASK_SUBTASK_REOPENED": "Subtask reopened.",
    }

    def _audit(self, actor: User, project: V2Project, task: Task, action: str, before: dict | None, after: dict | None) -> None:
        self.db.add(V2AuditEvent(
            actor_user_id=actor.id, action=action, entity_type="task", entity_id=task.id, project_id=project.id,
            source="portal", before_json=before, after_json=after, reason=self._REASONS[action], occurred_at=datetime.now(timezone.utc),
        ))

    def _result(self, task: Task) -> list[dict]:
        self.db.commit()
        rows = self._rows(task.id)
        ids = {row.done_by for row in rows if row.done_by}
        names = {user.id: user.name for user in self.db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
        return [subtask_json(row, names) for row in rows]

    # ---- reads ------------------------------------------------------------

    def list(self, project_id: uuid.UUID, task_id: uuid.UUID, actor: User) -> list[dict]:
        project = self.db.get(V2Project, project_id)
        if not project:
            raise HTTPException(404, "Project not found.")
        if not self._is_admin(actor) and not self._roles(project.id, actor):
            raise HTTPException(403, "You do not have access to this project.")
        rows = self._rows(task_id)
        ids = {row.done_by for row in rows if row.done_by}
        names = {user.id: user.name for user in self.db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
        return [subtask_json(row, names) for row in rows if row.project_id == project.id]

    # ---- shaping the checklist -------------------------------------------

    def add(self, project_id: uuid.UUID, task_id: uuid.UUID, actor: User, titles: list[str]) -> list[dict]:
        project, task = self._load(project_id, task_id, actor, plan=True)
        clean = [_clean_title(title) for title in titles if (title or "").strip()]
        if not clean:
            raise HTTPException(422, "A subtask needs a title.")
        rows = self._rows(task.id)
        if len(rows) + len(clean) > MAX_SUBTASKS:
            raise HTTPException(422, f"A task can have at most {MAX_SUBTASKS} subtasks.")
        start = max((row.sequence_no for row in rows), default=0)
        for offset, title in enumerate(clean, start=1):
            self.db.add(TaskSubtask(project_id=project.id, task_id=task.id, sequence_no=start + offset, title=title, created_by=actor.id))
        self._audit(actor, project, task, "TASK_SUBTASKS_ADDED", None, {"titles": clean})
        return self._result(task)

    def rename(self, project_id: uuid.UUID, task_id: uuid.UUID, subtask_id: uuid.UUID, actor: User, title: str) -> list[dict]:
        project, task = self._load(project_id, task_id, actor, plan=True)
        row = self._subtask(task, subtask_id)
        before = row.title
        row.title = _clean_title(title)
        if row.title != before:
            self._audit(actor, project, task, "TASK_SUBTASK_RENAMED", {"title": before}, {"title": row.title, "subtask_id": str(row.id)})
        return self._result(task)

    def remove(self, project_id: uuid.UUID, task_id: uuid.UUID, subtask_id: uuid.UUID, actor: User) -> list[dict]:
        project, task = self._load(project_id, task_id, actor, plan=True)
        row = self._subtask(task, subtask_id)
        self._audit(actor, project, task, "TASK_SUBTASK_REMOVED", {"title": row.title, "subtask_id": str(row.id), "done": row.done_at is not None}, None)
        self.db.delete(row)
        return self._result(task)

    def reorder(self, project_id: uuid.UUID, task_id: uuid.UUID, actor: User, ordered_ids: list[uuid.UUID]) -> list[dict]:
        project, task = self._load(project_id, task_id, actor, plan=True)
        rows = {row.id: row for row in self._rows(task.id)}
        if set(ordered_ids) != set(rows) or len(ordered_ids) != len(rows):
            raise HTTPException(422, "Send every subtask of the task, once each, in the new order.")
        for index, subtask_id in enumerate(ordered_ids, start=1):
            rows[subtask_id].sequence_no = index
        return self._result(task)

    # ---- ticking off ------------------------------------------------------

    def set_done(self, project_id: uuid.UUID, task_id: uuid.UUID, subtask_id: uuid.UUID, actor: User, done: bool) -> list[dict]:
        project, task = self._load(project_id, task_id, actor, plan=False)
        row = self._subtask(task, subtask_id)
        if done and row.done_at is None:
            row.done_at, row.done_by = datetime.now(timezone.utc), actor.id
            self._audit(actor, project, task, "TASK_SUBTASK_DONE", None, {"title": row.title, "subtask_id": str(row.id)})
        elif not done and row.done_at is not None:
            row.done_at, row.done_by = None, None
            self._audit(actor, project, task, "TASK_SUBTASK_REOPENED", None, {"title": row.title, "subtask_id": str(row.id)})
        return self._result(task)
