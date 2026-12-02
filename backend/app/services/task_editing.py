"""Editing a running project's tasks, as far as it is safe to.

What can change, and by whom (Admin, Super Admin, or the project's PM or
Supervisor - the people who plan the work):

- A task's details: title, instructions, phase, category, and whether proof
  is needed to finish. Not a cancelled task. Turning "proof needed" on for a
  task that is already submitted or finished is refused, because the work it
  would ask proof for has already been handed in.
- What a task waits on ("dependencies"): add or remove a predecessor.
  * Adding: only for a task that hasn't started (planned / ready) - a wait
    on work already under way means nothing - never on a cancelled task,
    and never in a way that makes a loop.
  * Removing: any time before the task is finished. The task may then be
    able to start straight away.

Dates are changed through `TaskRescheduleService`, tasks are added through
`ProjectTaskAdditionService` and removed by cancelling them, and subtasks
through `TaskSubtaskService`. The locked baseline (the original plan) is
never touched; every change is written to the audit trail.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.execution_models import ProjectBaseline, Task, TaskDependency
from app.models import User, UserRole
from app.project_models import V2AuditEvent, V2Project
from app.services.task_subtasks import PLANNERS, project_roles

EDITABLE_FIELDS = ("title", "description", "phase", "category", "evidence_required")
NOT_STARTED = {"planned", "ready"}
HANDED_IN = {"submitted", "verified", "approval_pending", "completed"}


class TaskEditingService:
    def __init__(self, db: Session):
        self.db = db

    def _require_planner(self, project_id: uuid.UUID, actor: User) -> V2Project:
        project = self.db.get(V2Project, project_id)
        if not project:
            raise HTTPException(404, "Project not found.")
        if project.status in {"completed", "archived"}:
            raise HTTPException(409, "A completed or archived project can't be edited.")
        if actor.role in (UserRole.super_admin, UserRole.admin):
            return project
        roles = project_roles(self.db, project.id, actor)
        if not roles:
            raise HTTPException(403, "You do not have access to this project.")
        if not roles & PLANNERS:
            raise HTTPException(403, "Only Admin, or this project's PM or Supervisor, can edit its tasks.")
        return project

    def _task(self, project: V2Project, task_id: uuid.UUID) -> Task:
        task = self.db.scalar(select(Task).where(Task.id == task_id, Task.project_id == project.id).with_for_update())
        if not task:
            raise HTTPException(404, "Task not found.")
        return task

    _DEFAULT_REASONS = {
        "TASK_DETAILS_UPDATED": "Task details edited.", "TASK_DEPENDENCY_ADDED": "Task set to wait on another.",
        "TASK_DEPENDENCY_REMOVED": "Task no longer waits on another.",
    }

    def _audit(self, actor: User, project: V2Project, task: Task, action: str, before: dict | None, after: dict | None, reason: str | None) -> None:
        self.db.add(V2AuditEvent(
            actor_user_id=actor.id, action=action, entity_type="task", entity_id=task.id, project_id=project.id,
            source="portal", before_json=before, after_json=after, reason=reason or self._DEFAULT_REASONS[action], occurred_at=datetime.now(timezone.utc),
        ))

    # ---- details --------------------------------------------------------

    def update_details(self, project_id: uuid.UUID, task_id: uuid.UUID, actor: User, changes: dict, reason: str | None) -> Task:
        project = self._require_planner(project_id, actor)
        task = self._task(project, task_id)
        if task.lifecycle_status == "cancelled":
            raise HTTPException(409, "A cancelled task can't be edited.")
        changes = {field: value for field, value in changes.items() if field in EDITABLE_FIELDS}
        if "title" in changes:
            changes["title"] = (changes["title"] or "").strip()
            if not changes["title"]:
                raise HTTPException(422, "The task needs a title.")
        for field in ("description", "phase", "category"):
            if field in changes:
                changes[field] = (changes[field] or "").strip() or None
        if changes.get("evidence_required") and not task.evidence_required and task.lifecycle_status in HANDED_IN:
            raise HTTPException(409, "This task's work has already been handed in, so proof can't be required now.")
        before = {field: getattr(task, field) for field in changes}
        changed = {field: value for field, value in changes.items() if before[field] != value}
        if not changed:
            raise HTTPException(422, "Nothing changed.")
        for field, value in changed.items():
            setattr(task, field, value)
        self._audit(actor, project, task, "TASK_DETAILS_UPDATED", {f: before[f] for f in changed}, changed, (reason or "").strip() or None)
        self.db.commit()
        self.db.refresh(task)
        return task

    # ---- what a task waits on ------------------------------------------

    def _creates_loop(self, project_id: uuid.UUID, predecessor_id: uuid.UUID, successor_id: uuid.UUID) -> bool:
        """Would `predecessor -> successor` close a loop? It does if the
        predecessor is already (transitively) after the successor."""
        edges: dict[uuid.UUID, list[uuid.UUID]] = {}
        for pred, succ in self.db.execute(select(TaskDependency.predecessor_task_id, TaskDependency.successor_task_id).where(TaskDependency.project_id == project_id)):
            edges.setdefault(pred, []).append(succ)
        stack, seen = [successor_id], set()
        while stack:
            node = stack.pop()
            if node == predecessor_id:
                return True
            if node in seen:
                continue
            seen.add(node)
            stack.extend(edges.get(node, []))
        return False

    def add_predecessor(self, project_id: uuid.UUID, task_id: uuid.UUID, actor: User, predecessor_id: uuid.UUID, kind: str, reason: str | None) -> TaskDependency:
        project = self._require_planner(project_id, actor)
        task = self._task(project, task_id)
        if task.lifecycle_status not in NOT_STARTED:
            raise HTTPException(409, "Only a task that hasn't started can be made to wait on another.")
        if predecessor_id == task.id:
            raise HTTPException(422, "A task can't wait on itself.")
        predecessor = self.db.scalar(select(Task).where(Task.id == predecessor_id, Task.project_id == project.id))
        if not predecessor:
            raise HTTPException(422, "That task isn't in this project.")
        if predecessor.lifecycle_status == "cancelled":
            raise HTTPException(422, "A task can't wait on a cancelled task.")
        existing = self.db.scalar(select(TaskDependency).where(
            TaskDependency.project_id == project.id, TaskDependency.predecessor_task_id == predecessor.id, TaskDependency.successor_task_id == task.id,
        ))
        if existing:
            raise HTTPException(409, f"{task.original_code} already waits on {predecessor.original_code}.")
        if self._creates_loop(project.id, predecessor.id, task.id):
            raise HTTPException(422, f"{predecessor.original_code} already comes after {task.original_code}, so this would make a loop.")
        baseline_id = task.baseline_id or self.db.scalar(select(ProjectBaseline.id).where(ProjectBaseline.project_id == project.id).order_by(ProjectBaseline.locked_at.desc()))
        rule = f"Starts after {predecessor.original_code} is finished." if kind == "finish_to_start" else f"Starts once {predecessor.original_code} has started."
        dependency = TaskDependency(
            project_id=project.id, baseline_id=baseline_id, project_dependency_id=None,
            predecessor_task_id=predecessor.id, successor_task_id=task.id, dependency_type=kind,
            blocking=True, rule_text=rule, created_from_baseline=False,
        )
        self.db.add(dependency)
        self._audit(actor, project, task, "TASK_DEPENDENCY_ADDED", None,
                    {"predecessor_task_id": str(predecessor.id), "predecessor_code": predecessor.original_code, "dependency_type": kind},
                    (reason or "").strip() or None)
        self.db.commit()
        return dependency

    def remove_predecessor(self, project_id: uuid.UUID, task_id: uuid.UUID, actor: User, predecessor_id: uuid.UUID, reason: str | None) -> None:
        project = self._require_planner(project_id, actor)
        task = self._task(project, task_id)
        if task.lifecycle_status in {"completed", "cancelled"}:
            raise HTTPException(409, "A finished task's waits can't change.")
        rows = list(self.db.scalars(select(TaskDependency).where(
            TaskDependency.project_id == project.id, TaskDependency.predecessor_task_id == predecessor_id, TaskDependency.successor_task_id == task.id,
        )).all())
        if not rows:
            raise HTTPException(404, "This task doesn't wait on that one.")
        predecessor = self.db.get(Task, predecessor_id)
        for row in rows:
            self.db.delete(row)
        self._audit(actor, project, task, "TASK_DEPENDENCY_REMOVED",
                    {"predecessor_task_id": str(predecessor_id), "predecessor_code": predecessor.original_code if predecessor else None}, None,
                    (reason or "").strip() or None)
        self.db.commit()
