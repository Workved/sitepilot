"""Reminders around material orders, on Indian Standard Time.

Run by the daily task prompts scheduler (every few minutes); each reminder
only goes out inside its IST window and at most once per order:

  reminder            IST window    orders                                    event
  draft_due           09:00-13:00   draft for a task, today >= delivery date   material_order.draft_due
                                    - longest lead time - 1 day                 (PM + Supervisor)
  delivery_reminder   09:00-13:00   sent / accepted, delivery tomorrow          material_order.delivery_reminder
                                                                                (vendor: Will deliver / Can't deliver)
  delivery_overdue    09:00-13:00   sent / accepted, delivery date has passed   material_order.delivery_overdue
                                                                                (PM + Supervisor)

Once only: the order's own column (draft_reminded_at, delivery_reminded_at,
delivery_checked_at) is claimed with "update ... where <column> is null"
in the same transaction as the outbox event, so a second pass or a second
server finds it taken and sends nothing. Moving the delivery date clears
the columns, so the new date gets its own reminders.

Only active projects are considered, and nothing runs while
settings.material_order_whatsapp_enabled is off (claiming a reminder that
was never sent would silence it for good).
"""

from __future__ import annotations

import logging
from datetime import datetime, time, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.execution_models import Task
from app.material_models import Material, MaterialOrder, MaterialOrderItem
from app.project_models import V2Project
from app.services.materials import MaterialService, date_label
from app.services.task_reminders import ist_now
from app.vendor_models import V2Vendor

logger = logging.getLogger(__name__)

SEND_FROM = time(9, 0)
SEND_UNTIL = time(13, 0)
SENT = ("sent", "accepted")


class MaterialReminderService:
    def __init__(self, db: Session):
        self.db = db
        self.orders = MaterialService(db)

    def send_due(self, now: datetime) -> list[tuple[str, MaterialOrder]]:
        """Every material reminder due at `now`. Returns (reminder, order)
        for each one newly queued."""
        if not settings.material_order_whatsapp_enabled:
            return []
        local = ist_now(now)
        if not (SEND_FROM <= local.time() <= SEND_UNTIL):
            return []
        today = local.date()
        queued: list[tuple[str, MaterialOrder]] = []
        for reminder, column, orders in (
            ("draft_due", MaterialOrder.draft_reminded_at, self._drafts_due(today)),
            ("delivery_reminder", MaterialOrder.delivery_reminded_at, self._open_orders(MaterialOrder.delivery_date == today + timedelta(days=1), MaterialOrder.delivery_reminded_at)),
            ("delivery_overdue", MaterialOrder.delivery_checked_at, self._open_orders(MaterialOrder.delivery_date < today, MaterialOrder.delivery_checked_at)),
        ):
            for order, extra in orders:
                if self._claim(order, column, now):
                    queued.append((reminder, order))
                    self._send(reminder, order, extra)
                    self.db.commit()
        return queued

    def _active(self, query):
        return query.join(V2Project, V2Project.id == MaterialOrder.project_id).where(V2Project.status == "active")

    def _drafts_due(self, today) -> list[tuple[MaterialOrder, dict]]:
        drafts = self.db.scalars(self._active(select(MaterialOrder)).where(
            MaterialOrder.status == "draft", MaterialOrder.task_id.is_not(None), MaterialOrder.draft_reminded_at.is_(None),
        )).all()
        if not drafts:
            return []
        lead = dict(self.db.execute(
            select(MaterialOrderItem.order_id, func.max(Material.lead_time_days))
            .join(Material, Material.id == MaterialOrderItem.material_id)
            .where(MaterialOrderItem.order_id.in_([d.id for d in drafts]))
            .group_by(MaterialOrderItem.order_id)
        ).all())
        due = []
        for draft in drafts:
            days = int(lead.get(draft.id) or 1)
            if today >= draft.delivery_date - timedelta(days=days + 1):
                task = self.db.get(Task, draft.task_id)
                vendor = self.db.get(V2Vendor, draft.vendor_id) if draft.vendor_id else None
                due.append((draft, {
                    "task_label": f"{task.original_code} {task.title}" if task else "-",
                    "task_start_label": date_label(task.planned_start_date) if task and task.planned_start_date else date_label(draft.delivery_date),
                    "vendor_label": vendor.name if vendor else "Not picked yet",
                    "lead_days": str(days),
                }))
        return due

    def _open_orders(self, when, column) -> list[tuple[MaterialOrder, dict]]:
        orders = self.db.scalars(self._active(select(MaterialOrder)).where(
            MaterialOrder.status.in_(SENT), when, column.is_(None),
        )).all()
        result = []
        for order in orders:
            vendor = self.db.get(V2Vendor, order.vendor_id)
            result.append((order, {"vendor_label": vendor.name if vendor else "-"}))
        return result

    def _claim(self, order: MaterialOrder, column, now: datetime) -> bool:
        claimed = self.db.execute(
            update(MaterialOrder).where(MaterialOrder.id == order.id, column.is_(None))
            .values({column.key: now}).execution_options(synchronize_session=False)
        ).rowcount
        if claimed != 1:
            self.db.rollback()
            return False
        return True

    def _send(self, reminder: str, order: MaterialOrder, extra: dict) -> None:
        event = {
            "draft_due": "material_order.draft_due",
            "delivery_reminder": "material_order.delivery_reminder",
            "delivery_overdue": "material_order.delivery_overdue",
        }[reminder]
        self.orders._emit(order, event, extra=extra, idempotency_key=f"{event}:{order.id}:{order.delivery_date.isoformat()}")
