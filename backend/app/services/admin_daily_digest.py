"""The 5 PM urgent digest for Admins and Super Admins.

Admins get no routine WhatsApp messages (see `message_dispatch.py`). Instead,
once a day at 17:00 IST, every active project with something urgent sends
them one message (`admin.daily_urgent_digest`) with these counts, worked out
from live data at that moment:

* delayed tasks - not completed or cancelled, planned end date before today
  (milestones excluded), plus the most-delayed one and by how many days;
* delays reported today - `TaskDelayEvent` rows recorded today (IST);
* overdue approvals - external approvals not yet decided, due before today;
* escalations - tasks and approvals that reached the Admin-escalation stage
  (no update after a follow-up) and are still open.

A project with all four at zero sends nothing. The digest goes out at most
once per project per IST day: the outbox idempotency key carries the date.
The send window runs to `LAST_SEND_AT`, so a pass missed at 17:00 (a deploy,
a restart) still sends it, but never late at night.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.config import settings
from app.execution_models import EscalationTracking, ProjectExternalApproval, Task, TaskDelayEvent
from app.project_models import V2Project
from app.services.message_dispatch import ADMIN_DIGEST_EVENT
from app.services.outbox import OutboxService
from app.services.task_reminders import IST, ist_now

logger = logging.getLogger(__name__)

SEND_AT = time(17, 0)
LAST_SEND_AT = time(20, 0)

FINISHED_TASK_STATUSES = ("completed", "cancelled")
UNDECIDED_APPROVAL_STATUSES = ("unassigned", "assigned", "submitted")


@dataclass(frozen=True)
class ProjectUrgency:
    delayed_tasks: int
    most_delayed_task: str | None
    most_delayed_days: int
    delays_reported_today: int
    overdue_approvals: int
    escalations: int

    @property
    def is_urgent(self) -> bool:
        return bool(self.delayed_tasks or self.delays_reported_today or self.overdue_approvals or self.escalations)


def _days(count: int) -> str:
    return f"{count} day" if count == 1 else f"{count} days"


class AdminDailyDigestService:
    def __init__(self, db: Session):
        self.db = db

    def send_due(self, now: datetime) -> list[V2Project]:
        """Queues today's digest for every active project with something
        urgent, if `now` is inside the IST send window. Returns the projects
        a digest was newly queued for."""
        if not settings.admin_daily_digest_enabled:
            return []
        local = ist_now(now)
        if not (SEND_AT <= local.time() <= LAST_SEND_AT):
            return []
        today = local.date()
        queued = []
        for project in self.db.scalars(select(V2Project).where(V2Project.status == "active").order_by(V2Project.name)).all():
            try:
                if self._queue(project, today):
                    queued.append(project)
                self.db.commit()
            except Exception:
                logger.exception("Admin digest failed for project %s; skipping it.", project.id)
                self.db.rollback()
        return queued

    def _queue(self, project: V2Project, today: date) -> bool:
        urgency = self.urgency(project.id, today)
        if not urgency.is_urgent:
            return False
        most_delayed = (
            f"{urgency.most_delayed_task} - {_days(urgency.most_delayed_days)} late"
            if urgency.most_delayed_task else "None"
        )
        event = OutboxService(self.db).emit(
            event_type=ADMIN_DIGEST_EVENT,
            aggregate_type="project",
            aggregate_id=project.id,
            payload={
                "project_id": str(project.id),
                "project_name": project.name,
                "project_code": project.code,
                "digest_date": today.strftime("%d %b %Y"),
                "delayed_tasks": str(urgency.delayed_tasks),
                "most_delayed": most_delayed,
                "delays_reported_today": str(urgency.delays_reported_today),
                "overdue_approvals": str(urgency.overdue_approvals),
                "escalations": str(urgency.escalations),
            },
            idempotency_key=f"project:{project.id}:{ADMIN_DIGEST_EVENT}:{today.isoformat()}",
        )
        return event is not None

    def urgency(self, project_id: uuid.UUID, today: date) -> ProjectUrgency:
        not_milestone = or_(Task.task_kind.is_(None), Task.task_kind != "milestone")
        delayed = self.db.scalars(
            select(Task)
            .where(
                Task.project_id == project_id,
                Task.lifecycle_status.notin_(FINISHED_TASK_STATUSES),
                Task.planned_end_date < today,
                not_milestone,
            )
            .order_by(Task.planned_end_date, Task.template_sequence)
        ).all()
        worst = delayed[0] if delayed else None

        day_start = datetime.combine(today, time.min, tzinfo=IST)
        delays_today = self.db.scalar(
            select(func.count(TaskDelayEvent.id)).where(
                TaskDelayEvent.project_id == project_id,
                TaskDelayEvent.created_at >= day_start,
                TaskDelayEvent.created_at < day_start + timedelta(days=1),
            )
        ) or 0

        overdue_approvals = self.db.scalar(
            select(func.count(ProjectExternalApproval.id)).where(
                ProjectExternalApproval.project_id == project_id,
                ProjectExternalApproval.status.in_(UNDECIDED_APPROVAL_STATUSES),
                ProjectExternalApproval.due_at < today,
            )
        ) or 0

        # An escalation row can outlive its condition (see `EscalationTracking`),
        # so only count ones whose task/approval is still unfinished.
        open_escalation = (EscalationTracking.stage == "admin_escalation") & EscalationTracking.resolved_at.is_(None)
        task_escalations = self.db.scalar(
            select(func.count(EscalationTracking.id))
            .join(Task, (EscalationTracking.entity_type == "task") & (Task.id == EscalationTracking.entity_id))
            .where(open_escalation, Task.project_id == project_id, Task.lifecycle_status.notin_(FINISHED_TASK_STATUSES))
        ) or 0
        approval_escalations = self.db.scalar(
            select(func.count(EscalationTracking.id))
            .join(
                ProjectExternalApproval,
                (EscalationTracking.entity_type == "project_external_approval")
                & (ProjectExternalApproval.id == EscalationTracking.entity_id),
            )
            .where(
                open_escalation,
                ProjectExternalApproval.project_id == project_id,
                ProjectExternalApproval.status.in_(UNDECIDED_APPROVAL_STATUSES),
            )
        ) or 0

        return ProjectUrgency(
            delayed_tasks=len(delayed),
            most_delayed_task=f"{worst.original_code} {worst.title}" if worst else None,
            most_delayed_days=(today - worst.planned_end_date).days if worst else 0,
            delays_reported_today=delays_today,
            overdue_approvals=overdue_approvals,
            escalations=task_escalations + approval_escalations,
        )
