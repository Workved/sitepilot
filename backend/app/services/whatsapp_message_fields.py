"""Readable fields for the v2 WhatsApp templates (`message_templates.V2_TEMPLATES`).

Builds on `whatsapp_template_fields.template_fields` (task label, project
name, `*_label` / `*_ref` keys) and adds what the v2 templates show: people's
names, the site contact, the project code for the "Open in SiteOps" button,
date ranges, and per-event wording ("Overdue since 05 Dec", "due tomorrow").

A few fields depend on who receives the message (their role on the project,
their vendor company), so `message_fields` takes the recipient too.

Read-only; a missing record degrades to "-" (or a sensible word) instead of
raising, the same contract as `template_fields`.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.execution_models import (
    ProjectExternalApproval,
    Task,
    TaskBlocker,
    TaskDelayEvent,
    TaskProgressUpdate,
    TaskSupportAssignment,
)
from app.models import EmployeeProfile, User
from app.project_models import ProjectRoleChange, V2Project, V2ProjectExternalGate, V2ProjectMembership
from app.services.whatsapp_role_labels import whatsapp_role_label
from app.services.whatsapp_template_fields import readable_date, readable_label, template_fields
from app.vendor_models import TaskVendorAssignment, V2Vendor, V2VendorContact

IST = timezone(timedelta(hours=5, minutes=30), "IST")
TERMINAL_STATUSES = ("completed", "cancelled")
NOT_ASSIGNED = "Not assigned"

# What a review decision is called in the message.
REVIEW_RESULT_LABELS = {"verified": "Verified", "approved": "Approved", "rejected": "Rework needed"}
ROLE_CHANGE_OUTCOMES = {
    "project.role_change_requested": "requested",
    "project.role_change_approved": "approved",
    "project.role_change_rejected": "rejected",
}
APPROVAL_REMINDER_STAGES = {
    "project_external_approval.due_reminder": "due tomorrow",
    "project_external_approval.followup_required": "overdue",
    "project_external_approval.escalated_to_admin": "escalated",
}
HEALTH_LABELS = {"on_track": "On track", "waiting_external": "Waiting on the authority", "blocked": "Blocked", "need_help": "Needs help"}


def _uuid(value: object) -> uuid.UUID | None:
    if not value:
        return None
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError):
        return None


def _user(db: Session, user_id: object) -> User | None:
    resolved = _uuid(user_id)
    return db.get(User, resolved) if resolved else None


def _user_name(db: Session, user_id: object) -> str | None:
    user = _user(db, user_id)
    return user.name if user else None


def _employee_user(db: Session, employee_id: object) -> User | None:
    resolved = _uuid(employee_id)
    employee = db.get(EmployeeProfile, resolved) if resolved else None
    return db.get(User, employee.user_id) if employee else None


def _employee_name(db: Session, employee_id: object) -> str | None:
    user = _employee_user(db, employee_id)
    return user.name if user else None


def _name_and_phone(name: str | None, phone: str | None) -> str | None:
    if not name:
        return None
    return f"{name}, {phone}" if phone else name


def _role_people(db: Session, project_id: uuid.UUID, role: str) -> list[User]:
    return list(db.scalars(
        select(User)
        .join(EmployeeProfile, EmployeeProfile.user_id == User.id)
        .join(V2ProjectMembership, V2ProjectMembership.employee_id == EmployeeProfile.id)
        .where(
            V2ProjectMembership.project_id == project_id,
            V2ProjectMembership.project_role == role,
            V2ProjectMembership.ends_at.is_(None),
            User.active.is_(True),
        )
        .order_by(V2ProjectMembership.starts_at, User.name)
    ).all())


def _first_contact(db: Session, project_id: uuid.UUID, role: str) -> str | None:
    people = _role_people(db, project_id, role)
    return _name_and_phone(people[0].name, people[0].phone) if people else None


def _date_range(start: object, end: object) -> str | None:
    start_label, end_label = readable_date(start), readable_date(end)
    if start_label and end_label:
        return f"{start_label} to {end_label}"
    return start_label or end_label


def _task_assignees(db: Session, task: Task) -> str:
    """Who is doing the task: its support-assigned employees, else its
    vendor(s), else "Not assigned"."""
    names = list(db.scalars(
        select(User.name)
        .join(EmployeeProfile, EmployeeProfile.user_id == User.id)
        .join(TaskSupportAssignment, TaskSupportAssignment.employee_id == EmployeeProfile.id)
        .where(TaskSupportAssignment.task_id == task.id, TaskSupportAssignment.status == "active")
        .order_by(User.name)
    ).all())
    if names:
        return ", ".join(names)
    vendor_names = list(db.scalars(
        select(V2Vendor.name)
        .join(TaskVendorAssignment, TaskVendorAssignment.vendor_id == V2Vendor.id)
        .where(
            TaskVendorAssignment.task_id == task.id,
            TaskVendorAssignment.ends_at.is_(None),
            TaskVendorAssignment.status != "declined",
        )
        .order_by(TaskVendorAssignment.created_at)
    ).all())
    return ", ".join(vendor_names) or NOT_ASSIGNED


def _weekly_counts(db: Session, project_id: uuid.UUID, now: datetime) -> dict:
    today = now.astimezone(IST).date()
    week_start = today - timedelta(days=6)
    week_start_at = datetime.combine(week_start, datetime.min.time(), IST)
    tasks = Task.project_id == project_id
    return {
        "week_label": f"{week_start:%d %b} - {today:%d %b}",
        "tasks_done": db.scalar(select(func.count()).where(
            tasks, Task.lifecycle_status == "completed", Task.actual_finish_at >= week_start_at,
        )) or 0,
        "tasks_in_progress": db.scalar(select(func.count()).where(tasks, Task.lifecycle_status == "in_progress")) or 0,
        "tasks_overdue": db.scalar(select(func.count()).where(
            tasks, Task.planned_end_date < today, Task.lifecycle_status.not_in(TERMINAL_STATUSES),
        )) or 0,
        "open_blockers": db.scalar(select(func.count()).where(
            TaskBlocker.project_id == project_id, TaskBlocker.resolved_at.is_(None),
        )) or 0,
    }


def message_fields(
    db: Session,
    event_type: str,
    payload: dict,
    *,
    recipient_employee_id: uuid.UUID | None = None,
    recipient_vendor_contact_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> dict:
    fields = template_fields(db, payload)
    put = fields.setdefault

    task = db.get(Task, _uuid(payload.get("task_id"))) if _uuid(payload.get("task_id")) else None
    approval = None
    if _uuid(payload.get("approval_id")):
        approval = db.get(ProjectExternalApproval, _uuid(payload["approval_id"]))
    project_id = _uuid(payload.get("project_id")) or (task.project_id if task else None) or (
        approval.project_id if approval else None
    )
    project = db.get(V2Project, project_id) if project_id else None

    # ---- project ---------------------------------------------------------
    if project is not None:
        put("project_name", project.name)
        put("project_code", project.code)
        put("site_address", project.site_address)
        put("pm_contact", _first_contact(db, project.id, "project_manager"))
        put("site_contact", _first_contact(db, project.id, "site_supervisor") or fields.get("pm_contact"))

    # ---- recipient --------------------------------------------------------
    if recipient_vendor_contact_id is not None:
        contact = db.get(V2VendorContact, recipient_vendor_contact_id)
        vendor = db.get(V2Vendor, contact.vendor_id) if contact else None
        if vendor is not None:
            fields["recipient_vendor_name"] = vendor.name
    if recipient_employee_id is not None and project is not None:
        role = db.scalar(
            select(V2ProjectMembership.project_role).where(
                V2ProjectMembership.project_id == project.id,
                V2ProjectMembership.employee_id == recipient_employee_id,
                V2ProjectMembership.ends_at.is_(None),
            ).limit(1)
        )
        if role:
            fields["recipient_role_label"] = whatsapp_role_label(project_role=role)

    # ---- task -----------------------------------------------------------
    if task is not None:
        put("task_start_label", readable_date(task.planned_start_date))
        put("task_end_label", readable_date(task.planned_end_date))
        put("task_status_label", readable_label(task.lifecycle_status))
        put("assignee_names", _task_assignees(db, task))

    # ---- per event ---------------------------------------------------------
    if event_type == "task.status_changed":
        put("actor_name", _user_name(db, payload.get("actor_user_id")) or "SiteOps")
    elif event_type in ("task.verification_recorded", "task.approval_recorded"):
        decision = payload.get("decision")
        put("review_result_label", REVIEW_RESULT_LABELS.get(decision) or readable_label(decision))
        reviewer = _user(db, payload.get("verified_by") or payload.get("decided_by"))
        if reviewer is not None:
            put("reviewer_label", f"{reviewer.name} ({whatsapp_role_label(account_role=reviewer.role)})")
    elif event_type == "task.blocker_created":
        put("reporter_name", _user_name(db, payload.get("reported_by")))
    elif event_type == "task.blocker_resolved":
        blocker = db.get(TaskBlocker, _uuid(payload.get("blocker_id"))) if _uuid(payload.get("blocker_id")) else None
        put("blocker_type_label", readable_label(blocker.type) if blocker else None)
        put("resolver_name", _user_name(db, payload.get("resolved_by")))
    elif event_type == "task.delay_recorded":
        delay = db.get(TaskDelayEvent, _uuid(payload.get("delay_id"))) if _uuid(payload.get("delay_id")) else None
        put("delay_reason", delay.reason if delay else None)
    elif event_type == "task.support_assigned":
        put("employee_name", _employee_name(db, payload.get("employee_id")))
        put("responsibility_label", readable_label(payload.get("responsibility")))
    elif event_type == "task.support_ended":
        put("previous_employee_name", _employee_name(db, payload.get("previous_employee_id")))
        put("replacement_employee_name", _employee_name(db, payload.get("replacement_employee_id")))
        put("reason_code_label", readable_label(payload.get("reason_code")))
    elif event_type == "task.evidence_submitted":
        update_id = _uuid(payload.get("progress_update_id"))
        update = db.get(TaskProgressUpdate, update_id) if update_id else None
        put("submitter_name", _user_name(db, update.submitted_by) if update else None)
        put("update_type_label", readable_label(payload.get("update_type")))
    elif event_type == "task.added":
        put("added_by_name", _user_name(db, payload.get("added_by")))
    elif event_type == "task.rescheduled":
        put("old_dates_label", _date_range(payload.get("before_planned_start_date"), payload.get("before_planned_end_date")))
        put("new_dates_label", _date_range(payload.get("planned_start_date"), payload.get("planned_end_date")))
    elif event_type == "task.eod_followup_required" and task is not None:
        last = db.scalar(select(func.max(TaskProgressUpdate.created_at)).where(TaskProgressUpdate.task_id == task.id))
        last = last or task.created_at
        if last is not None:
            aware = last if last.tzinfo else last.replace(tzinfo=timezone.utc)
            put("last_update_label", aware.astimezone(IST).strftime("%d %b, %I:%M %p"))
    elif event_type == "task.escalated_to_admin":
        put("escalation_issue", f"No update for more than {payload.get('update_sla_hours') or '-'} hours")
    elif event_type == "task.sla_escalated":
        put("escalation_issue", f"Overdue since {fields.get('task_end_label') or readable_date(payload.get('planned_end_date')) or '-'}")

    # ---- external approvals ------------------------------------------------
    if approval is not None:
        gate = db.get(V2ProjectExternalGate, approval.project_gate_id)
        put("gate_name", gate.approval_name if gate else None)
        put("approval_due_label", readable_date(approval.due_at) or readable_date(payload.get("due_date")))
        assignee = _user(db, approval.assigned_to_user_id)
        put("approval_assignee_name", assignee.name if assignee else NOT_ASSIGNED)
    if event_type in ("project_external_approval.assigned", "project_external_approval.reassigned"):
        put("assigned_by_name", _user_name(db, payload.get("assigned_by")))
    elif event_type == "project_external_approval.submitted":
        put("approval_outcome", "Submitted")
        put("approval_actor_name", _user_name(db, payload.get("submitted_by")))
    elif event_type == "project_external_approval.decided":
        put("approval_outcome", str(payload.get("decision") or "decided").capitalize())
        put("approval_actor_name", _user_name(db, payload.get("decided_by")))
        put("approval_note", payload.get("reason"))
    elif event_type in APPROVAL_REMINDER_STAGES:
        put("approval_reminder_stage", APPROVAL_REMINDER_STAGES[event_type])

    # ---- project and people ------------------------------------------------
    if event_type in ("project.vendor_mapped", "project.vendor_removed"):
        put("vendor_company", fields.get("vendor_name"))
    if event_type in ROLE_CHANGE_OUTCOMES:
        put("role_change_outcome", ROLE_CHANGE_OUTCOMES[event_type])
        put("role_label", whatsapp_role_label(project_role=payload.get("role_type")))
        change = db.get(ProjectRoleChange, _uuid(payload.get("change_id"))) if _uuid(payload.get("change_id")) else None
        replacement = payload.get("replacement_employee_id") or (change.replacement_employee_id if change else None)
        put("role_change_person", _employee_name(db, replacement))
        put("role_change_reason", payload.get("reason") or readable_label(payload.get("reason_code")) or (
            readable_label(change.reason_code) if change else None
        ))
    if event_type == "report.weekly_summary_generated" and project is not None:
        for key, value in _weekly_counts(db, project.id, now or datetime.now(timezone.utc)).items():
            put(key, value)

    # ---- gate command confirmations (session text) ---------------------------
    if event_type.startswith("gate_confirmation."):
        put("health_label", HEALTH_LABELS.get(payload.get("health"), readable_label(payload.get("health"))))
        put("decision_label", readable_label(payload.get("decision")))

    return fields
