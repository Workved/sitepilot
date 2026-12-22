"""Plan Phase 4: task rescheduling with audit.

`TaskRescheduleService.reschedule` is the sole intentional exception to
`execution_models.Task.planned_start_date`/`planned_end_date`'s own comment
("Never rewritten by actual execution: the immutable baseline stays in
`planned_start_day`/`planned_end_day`"). Every other write path in this
codebase treats those two columns as read-only after `project_baseline.py`'s
initial resolution from the baseline day offsets. A reschedule is a
deliberate, audited replan decision - not an execution side effect - so this
service is the one place allowed to rewrite them directly; nothing else in
this codebase may.

Deliberately does NOT call `TaskLifecycleService.transition` and NEVER
writes `Task.lifecycle_status` - moving a task's planned dates is orthogonal
to its lifecycle state (BR-009), the same boundary Phase 3's advisory
overlays (`task_readiness_declaration.py`, `project_gate_status_check.py`) keep against their own tables. It reuses the
existing generic `V2AuditEvent` table exactly as `task_lifecycle.py`'s own
`TASK_STATUS_CHANGED` writes do - no new table.

Access: Supervisor/PM/Admin - the same scheduling-decision authority tier
`TaskLifecycleService._require_role_for_transition` grants for `ready`
(`_SUPERVISOR_OR_PM_TARGETS`), since a reschedule is a scheduling decision,
not an execution one (it deliberately does not use the executor-driven
Internal Employee tier that `in_progress`/`submitted` use).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.execution_models import Task, TaskDependency
from app.models import EmployeeProfile, User, UserRole
from app.project_models import V2AuditEvent, V2Project, V2ProjectMembership
from app.services.outbox import OutboxService
from app.services.task_schedule_cascade import Edge, PlannedTask, Shift, plan_dependent_shifts



def follow_material_orders(db, tasks) -> None:
    """Runs app.services.materials.follow_task_dates inside a savepoint, so
    a database without the material tables (some test setups) changes
    nothing."""
    from sqlalchemy.exc import OperationalError, ProgrammingError

    from app.services.materials import follow_task_dates

    try:
        with db.begin_nested():
            follow_task_dates(db, tasks)
    except (OperationalError, ProgrammingError):
        pass

class TaskRescheduleService:
    def __init__(self, db: Session):
        self.db = db

    # ---- access / role resolution -----------------------------------

    def _actor_project_roles(self, project_id: uuid.UUID, actor: User) -> set[str]:
        employee = self.db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == actor.id))
        if not employee:
            return set()
        rows = self.db.scalars(
            select(V2ProjectMembership.project_role).where(
                V2ProjectMembership.project_id == project_id,
                V2ProjectMembership.employee_id == employee.id,
                V2ProjectMembership.ends_at.is_(None),
            )
        )
        return set(rows)

    def _require_access(self, project_id: uuid.UUID, actor: User) -> V2Project:
        project = self.db.get(V2Project, project_id)
        if not project:
            raise HTTPException(404, "Project not found.")
        if actor.role in (UserRole.super_admin, UserRole.admin):
            return project
        if self._actor_project_roles(project_id, actor):
            return project
        raise HTTPException(403, "You do not have access to this project.")

    def _require_scheduler(self, project: V2Project, actor: User) -> None:
        """Supervisor, PM, or Admin/Super Admin - the same authority tier
        `TaskLifecycleService` grants scheduling decisions like `ready`.
        A reschedule is a scheduling decision, not an execution one, so
        this deliberately has no Internal-Employee-assignee fallback."""
        if actor.role in (UserRole.super_admin, UserRole.admin):
            return
        roles = self._actor_project_roles(project.id, actor)
        if "site_supervisor" in roles or "project_manager" in roles:
            return
        raise HTTPException(403, "Only the project's Supervisor, PM, or an Admin can reschedule a task.")

    def _get_task(self, project_id: uuid.UUID, task_id: uuid.UUID) -> Task:
        task = self.db.scalar(
            select(Task).where(Task.id == task_id, Task.project_id == project_id).with_for_update()
        )
        if not task:
            raise HTTPException(404, "Task not found.")
        return task

    # ---- dependents ---------------------------------------------------

    def _dependent_shifts(self, project: V2Project, task: Task, new_start: date, new_end: date) -> list[tuple[Task, Shift]]:
        """The not-yet-started tasks downstream of `task` that move with it
        (see `task_schedule_cascade`), paired with their rows."""
        rows = self.db.scalars(select(Task).where(Task.project_id == project.id)).all()
        edges = self.db.execute(
            select(TaskDependency.predecessor_task_id, TaskDependency.successor_task_id, TaskDependency.dependency_type)
            .where(TaskDependency.project_id == project.id, TaskDependency.blocking.is_(True))
        ).all()
        shifts = plan_dependent_shifts(
            [PlannedTask(row.id, row.lifecycle_status, row.planned_start_date, row.planned_end_date) for row in rows],
            [Edge(pred, succ, kind) for pred, succ, kind in edges],
            task.id, new_start, new_end,
            today=datetime.now(timezone.utc).date(),
            project_start=project.start_date,
        )
        by_id = {row.id: row for row in rows}
        return [(by_id[shift.task_id], shift) for shift in shifts]

    @staticmethod
    def _shift_out(row: Task, shift: Shift) -> dict:
        return {
            "task_id": row.id, "original_code": row.original_code, "title": row.title,
            "lifecycle_status": row.lifecycle_status,
            "from_start": shift.from_start, "from_end": shift.from_end,
            "to_start": shift.to_start, "to_end": shift.to_end, "days": shift.days,
        }

    def _validate_dates(self, new_planned_start_date: date, new_planned_end_date: date) -> None:
        # Mirrors the DB's own ck_v2_tasks_planned_end_after_start CHECK
        # constraint direction (planned_end_date >= planned_start_date),
        # validated here in Python before any write so a rejected
        # reschedule leaves the task exactly as it was.
        if new_planned_end_date < new_planned_start_date:
            raise HTTPException(422, "The new planned end date cannot be before the new planned start date.")

    def preview(
        self,
        project_id: uuid.UUID,
        task_id: uuid.UUID,
        actor: User,
        new_planned_start_date: date,
        new_planned_end_date: date,
    ) -> dict:
        """What a reschedule would move, without saving anything: the
        task's own change and every dependent that would move with it."""
        project = self._require_access(project_id, actor)
        self._require_scheduler(project, actor)
        task = self.db.scalar(select(Task).where(Task.id == task_id, Task.project_id == project.id))
        if not task:
            raise HTTPException(404, "Task not found.")
        self._validate_dates(new_planned_start_date, new_planned_end_date)
        return {
            "task_id": task.id,
            "from_start": task.planned_start_date, "from_end": task.planned_end_date,
            "to_start": new_planned_start_date, "to_end": new_planned_end_date,
            "dependents": [self._shift_out(row, shift) for row, shift in self._dependent_shifts(project, task, new_planned_start_date, new_planned_end_date)],
        }

    # ---- reschedule -----------------------------------------------------

    def _audit(self, actor: User, project: V2Project, task: Task, before: tuple, after: tuple, reason: str, occurred_at: datetime, moved_with: Task | None = None) -> None:
        after_json = {"planned_start_date": after[0].isoformat(), "planned_end_date": after[1].isoformat()}
        if moved_with is not None:
            after_json["moved_with_task_id"] = str(moved_with.id)
        self.db.add(V2AuditEvent(
            actor_user_id=actor.id,
            action="TASK_RESCHEDULED",
            entity_type="task",
            entity_id=task.id,
            project_id=project.id,
            source="portal",
            before_json={
                "planned_start_date": before[0].isoformat() if before[0] else None,
                "planned_end_date": before[1].isoformat() if before[1] else None,
            },
            after_json=after_json,
            reason=reason,
            occurred_at=occurred_at,
        ))

    def reschedule(
        self,
        project_id: uuid.UUID,
        task_id: uuid.UUID,
        actor: User,
        new_planned_start_date: date,
        new_planned_end_date: date,
        reason: str | None,
        move_dependents: bool = False,
    ) -> Task:
        project = self._require_access(project_id, actor)
        self._require_scheduler(project, actor)
        task = self._get_task(project.id, task_id)

        # Mirrors task_lifecycle.py's transition()'s own cancel-reason
        # validation style: normalize first, reject blank with 422 before
        # any mutation.
        clean_reason = (reason or "").strip()
        if not clean_reason:
            raise HTTPException(422, "A reason is required to reschedule a task.")
        self._validate_dates(new_planned_start_date, new_planned_end_date)

        before_start = task.planned_start_date
        before_end = task.planned_end_date
        # Planned before the task itself is rewritten: the shifts are
        # measured from its old dates.
        dependents = self._dependent_shifts(project, task, new_planned_start_date, new_planned_end_date) if move_dependents else []

        task.planned_start_date = new_planned_start_date
        task.planned_end_date = new_planned_end_date
        self.db.add(task)

        occurred_at = datetime.now(timezone.utc)
        self._audit(actor, project, task, (before_start, before_end), (new_planned_start_date, new_planned_end_date), clean_reason, occurred_at)
        # Each task that moves with it keeps its own audit row, so the
        # calendar shows it as moved and the weekly report lists it, with
        # the reason saying which change moved it.
        for row, shift in dependents:
            row.planned_start_date = shift.to_start
            row.planned_end_date = shift.to_end
            self.db.add(row)
            self._audit(actor, project, row, (shift.from_start, shift.from_end), (shift.to_start, shift.to_end),
                        f"Moved with {task.original_code}: {clean_reason}", occurred_at, moved_with=task)
        self.db.flush()
        # Material orders for these tasks: drafts move, sent orders ask.
        follow_material_orders(self.db, [task] + [row for row, _ in dependents])

        # One notification for the whole change, not one per moved task.
        OutboxService(self.db).emit(
            event_type="task.rescheduled",
            aggregate_type="task",
            aggregate_id=task.id,
            payload={
                "task_id": str(task.id),
                "project_id": str(project.id),
                "before_planned_start_date": before_start.isoformat() if before_start else None,
                "before_planned_end_date": before_end.isoformat() if before_end else None,
                "planned_start_date": new_planned_start_date.isoformat(),
                "planned_end_date": new_planned_end_date.isoformat(),
                "reason": clean_reason,
                "dependents_moved": len(dependents),
            },
            # A task can legitimately be rescheduled more than once, unlike
            # task_lifecycle.py's status-change key (fixed per
            # target_status - re-entering the same status is rejected by
            # ALLOWED_TRANSITIONS before emit() is ever reached, so no
            # suffix is needed there). This mirrors
            # project_gate_assignment.py's reassign/unassign event keys,
            # which timestamp-suffix for the exact same "this can
            # legitimately happen more than once" reason.
            idempotency_key=f"task:{task.id}:task.rescheduled:{occurred_at.isoformat()}",
        )

        try:
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        self.db.refresh(task)
        task.moved_dependents = [self._shift_out(row, shift) for row, shift in dependents]
        return task
