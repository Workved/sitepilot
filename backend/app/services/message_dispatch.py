"""Phase 2 U5: message delivery tracking + provider-agnostic dispatch (R7).

`MessageDispatchService.process_pending` is an internal dispatch process
(not a user-facing portal route, so it is not actor-gated the way
`TaskLifecycleService`/`TaskVendorAssignmentService` etc. are) that reads
pending `OutboxEvent` rows (`app.execution_models.OutboxEvent`, written by
`OutboxService.emit` - see `app.services.outbox`) and attempts delivery to
every resolved recipient via a `WhatsAppProviderAdapter`.

This unit is provider-agnostic and holds no opinion on which adapter it is
given. `SandboxProviderAdapter` (below) is a deterministic fake used for
infrastructure testing - no network call, no credentials. `MessageDispatchService(db)` with no `adapter` argument defaults to it. The real
sender, `MetaCloudApiAdapter` (`app.services.whatsapp_provider`), implements
the same `WhatsAppProviderAdapter` protocol; `app.services.outbox_scheduler`
is what actually chooses between the two per pass, based on whether real
credentials are configured (`backend/app/config.py`'s
`whatsapp_access_token`/`whatsapp_phone_number_id`) - this module itself
never reads that config.

`_resolve_pm_supervisor_recipients` (and therefore `_ACCOUNTABLE_ROLES`)
structurally excludes `UserRole.super_admin`: it only ever queries
`V2ProjectMembership.project_role in ('project_manager', 'site_supervisor')`,
and `project_role` never stores `'super_admin'` (see
`app.project_models.V2ProjectMembership` - the column's only values are
`'project_manager'`, `'site_supervisor'`, `'internal_employee'`). A Super
Admin acting on a project is never a project *member* and therefore can
never be selected as a notification recipient via that path, independent of
their `User.role`.

Admins and Super Admins get no routine WhatsApp traffic. They hear about
urgent problems once a day, in the 5 PM IST urgent digest
(`admin.daily_urgent_digest`, one per project with something urgent - see
`app.services.admin_daily_digest`). The only messages that still reach them
straight away are:

* requests only an Admin can act on (`_ADMIN_ACTION_EVENTS` and the
  no-eligible-reviewer cases in `_admin_action_needed`), and
* messages addressed to them personally: their own welcome/offboarding
  notice (`user` aggregate), replies to their own WhatsApp commands
  (`gate_command_confirmation`), and a gate assigned to them by name.

Everything else is filtered by `_hold_back_admins`, which also drops an
Admin who happens to be a PM/Supervisor member of the project: on that
project they still only get the digest.

Recipient resolution never silently drops a project member (PM/Supervisor)
or a vendor's primary contact for lacking a phone number: it always
resolves them to a `Recipient` (using `User.phone or ""` / `contact.phone
or contact.whatsapp or ""`) and lets them reach the adapter, which then
fails deterministically with `failure_code='missing_phone'`. This is a
deliberate deviation from an earlier draft of this unit's Approach notes,
which described silently skipping a phone-less recipient at resolution
time with "no delivery attempt for them, don't error". Two things pushed
this to resolve-then-fail instead: (1) the plan's own test scenarios
(a retry test that expects a first, failing `process_pending()` pass
against a recipient with no phone, and an error-path test that expects an
explicit `status='failed'` `MessageDelivery` row for exactly that
recipient) are only satisfiable if the recipient is actually resolved and
reaches the adapter - a silently-skipped recipient leaves no row and
nothing to retry; and (2) it is the better design regardless: a silently
dropped recipient leaves no queryable trace that a PM/Supervisor/vendor
contact couldn't be reached, whereas a `'failed'` row with
`failure_code='missing_phone'` is visible and actionable to ops. A
genuinely unresolvable recipient (no `EmployeeProfile` link, or no primary
vendor contact at all) is still skipped, since there is no row to even
construct in that case.

Idempotency / retry: `process_pending` never creates a second
`MessageDelivery` row for the same
(outbox_event_id, recipient, template) - see the unique index in
`supabase/migrations/202608040005_v2_message_deliveries.sql`. A recipient
whose prior attempt is `'failed'` is retried in place (existing row,
incremented `attempt_count`) rather than duplicated. A `'sent'`/
`'delivered'`/`'read'` prior attempt is left alone (already succeeded).

Outbox event re-selection: `process_pending` selects `OutboxEvent` rows
that are `status = 'pending'` OR are `status = 'dispatched'` but still have
at least one `MessageDelivery` row `status = 'failed'` against them - this
is a deliberate small widening of the plan's literal "query rows with
status='pending'" Approach note, needed to reconcile two requirements that
are otherwise in tension: (a) an event is marked `'dispatched'` after every
recipient has been attempted once, regardless of individual outcomes (so a
failed delivery to one recipient never blocks the others, and never leaves
the outbox event itself stuck mid-processing on a crash), and (b) a later
`process_pending()` call must still be able to retry a recipient whose
delivery previously failed (e.g. once their phone number is corrected).
Purely `'pending'`-only re-selection would satisfy (a) but never retry
anything after the first pass; this widened predicate satisfies both,
while a `'dispatched'` event with no failed deliveries is never
re-selected - so re-running `process_pending()` immediately after a fully
successful batch is still a safe no-op that creates zero new rows, exactly
as the plan's verification test scenario expects.

Not every failed delivery is retried every pass, though: a failure caused by
the recipient having no phone number (`missing_phone`) is only retried once they are reachable again, a template
rejection (`_PERMANENT_FAILURE_CODES`) is never retried, nothing is retried
more than `_MAX_DELIVERY_ATTEMPTS` times, and retries run fewest-attempts
first - see `_select_events`.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.execution_models import (
    MessageDelivery,
    OutboxEvent,
    ProjectExternalApproval,
    Task,
    TaskSupportAssignment,
)
from app.models import EmployeeProfile, User, UserRole
from app.project_models import V2ProjectMembership
from app.services.account_setup import mint_token
from app.config import settings
from app.services import evidence_storage
from app.services.message_templates import TemplateSpec, pick_item_variant, render_components, render_session_text, resolve_for
from app.services.task_approval import TaskApprovalService
from app.services.task_lifecycle import latest_submitter_user_id
from app.services.whatsapp_message_fields import message_fields
from app.services.whatsapp_template_fields import template_fields
from app.vendor_models import ProjectVendor, TaskVendorAssignment, V2Vendor, V2VendorContact

logger = logging.getLogger(__name__)

# The only two `V2ProjectMembership.project_role` values this service ever
# treats as notification recipients. `'super_admin'` is deliberately never
# in this tuple (and is not even a value `project_role` can hold - see the
# module docstring) - this is the structural proof R7 relies on.
_ACCOUNTABLE_ROLES = ("project_manager", "site_supervisor")

_SUCCEEDED_STATUSES = ("sent", "delivered", "read")

# Failures caused by the recipient being unreachable (no phone on file, or an
# offboarded account). Retrying them cannot succeed
# until that changes, so they are only retried once the recipient is
# reachable again - see `_select_events`.
_UNREACHABLE_FAILURE_CODES = ("missing_phone", "recipient_offboarded")

# Failures that resending the same message can never fix: a `TBD_`
# placeholder template, or Meta rejecting the template itself (missing /
# unapproved template, wrong parameter count or format). They need a fix in
# Meta Business Manager or the code, not another attempt every 30 seconds.
_PERMANENT_FAILURE_CODES = (
    "template_unapproved",
    "100",     # invalid parameter
    "131008",  # required parameter missing
    "131009",  # parameter value invalid
    "132000",  # parameter count mismatch
    "132001",  # template does not exist (name or language)
    "132005",  # translated text too long
    "132007",  # template format policy violation
    "132012",  # parameter format mismatch
    "132015",  # template paused
    "132016",  # template disabled
    # Deliveries left over from the removed Telegram channel - see
    # supabase/migrations/202611230001_v2_remove_telegram.sql.
    "channel_removed",
    "text_unsupported",  # free-form reply on a provider that can't send text
    "131047",  # free-form reply after the 24h customer-service window closed
)

# Any other failure (network errors, Meta 5xx, rate limits) is retried on
# later passes, but only this many times in total per delivery.
_MAX_DELIVERY_ATTEMPTS = 5

# The once-a-day urgent summary for Admins and Super Admins - the only
# routine message they get. See `app.services.admin_daily_digest`.
ADMIN_DIGEST_EVENT = "admin.daily_urgent_digest"

# Events that ask Admins to act because only an Admin can: an external
# approval (gate) submitted for decision - only an Admin may decide one
# (`project_gate_decision.py`). These still go out immediately.
_ADMIN_ACTION_EVENTS = frozenset({"project_external_approval.submitted"})

# Aggregates whose recipient is one specific person the message is about
# (their own welcome or offboarding, a reply to their own WhatsApp command,
# a vendor contact's welcome). An Admin is never held back from these.
_PERSONAL_AGGREGATES = frozenset({"user", "gate_command_confirmation", "vendor_contact"})

_ADMIN_USER_ROLES = (UserRole.admin, UserRole.super_admin)

# Phase 7: the four daily-prompt event types `daily_task_prompts.py` emits.
# Per the doc's own §5-§6 readiness/start/midday/EOD templates, the assigned
# Internal Employee is a receiver on all four - unlike the vendor-eligible
# set below, this one is not narrowed to exclude the EOD check.
_EMPLOYEE_ELIGIBLE_TASK_EVENTS: set[str] = {
    "task.readiness_check",
    "task.start_check",
    "task.midday_check",
    "task.eod_check",
}

# Events whose outcome the people doing the work must hear themselves
# (KTD10): see `_resolve_execution_participants`.
_EXECUTION_OUTCOME_EVENTS = frozenset({
    "task.status_changed",
    "task.verification_recorded",
    "task.approval_recorded",
})

# Reminders that go to their own audience instead of the
# default PM/Supervisor set: the pre-start warning to the assignee, the
# Supervisor and the vendor delegated to the task, the overdue warning to the assignee (the Supervisor when nobody
# is assigned), the overdue escalation to the PM. Admins see overdue tasks
# in the 5 PM digest instead.
_REMINDER_AUDIENCES: dict[str, frozenset[str]] = {
    "task.prestart_warning": frozenset({"assignee", "supervisor", "vendor"}),
    "task.sla_overdue": frozenset({"assignee", "supervisor_if_unassigned"}),
    "task.sla_escalated": frozenset({"pm"}),
}

# Gate events whose payload names a previous assignee who must also be told
# they are no longer responsible - by dispatch time the gate's current
# assignee is already someone else (reassign) or nobody (unassign).
_GATE_PREVIOUS_ASSIGNEE_EVENTS = frozenset({
    "project_external_approval.reassigned",
    "project_external_approval.unassigned",
})

# Support-assignment events and the payload keys naming the employee(s) they
# directly affect - each is notified in addition to the PM/Supervisor.
_SUPPORT_ASSIGNMENT_EMPLOYEE_KEYS: dict[str, tuple[str, ...]] = {
    "task.support_assigned": ("employee_id",),
    "task.support_ended": ("previous_employee_id", "replacement_employee_id"),
}

# Vendors get exactly three kinds of message: their project assignment
# (`project.activated` / their own `project.vendor_mapped`), their task
# assignment (`task.vendor_assigned`), and one reminder the day before the
# task (`task.prestart_warning`, see `_REMINDER_AUDIENCES`) - plus the notice
# when they are removed. No daily checks, delays or team news. A task's
# messages reach only the vendor(s) assigned to that task (a task can have
# several), never the project's other vendors.

# U1: the three `project`-aggregate event types (not emitted until later
# units - see this unit's own plan note) whose audience is "every active
# project member regardless of role, plus every vendor mapped to the
# project" rather than the default PM/Supervisor-only audience. This is a
# branch, not an addition: for these event types,
# `_resolve_all_project_members` + `_resolve_all_project_vendors` are called
# INSTEAD OF `_resolve_pm_supervisor_recipients` (whose entire result is
# already a subset of `_resolve_all_project_members`'s), so a project-
# activation-shaped event never resolves PM/Supervisor twice - see
# `_resolve_recipients`'s `project` branch.
_ALL_MEMBERS_PROJECT_EVENTS: set[str] = {
    "project.activated",
    "project.member_added",
    "project.vendor_mapped",
}


# Material orders (app/services/materials.py, material_reminders.py): who
# gets each event. Vendor events go to the vendor's primary contact.
VENDOR_ORDER_EVENTS = (
    "material_order.placed", "material_order.cancelled",
    "material_order.delivery_reminder", "material_order.changed",
)
STAFF_ORDER_EVENTS = (
    "material_order.vendor_responded", "material_order.draft_due",
    "material_order.task_moved", "material_order.delivery_overdue",
)


@dataclass(frozen=True)
class ProviderSendResult:
    """Outcome of one `WhatsAppProviderAdapter.send(...)` attempt."""

    ok: bool
    provider_message_id: str | None = None
    failure_code: str | None = None
    failure_reason: str | None = None


@dataclass(frozen=True)
class Recipient:
    """One resolved notification target. Exactly one of `employee_id` /
    `vendor_contact_id` is set, mirroring `MessageDelivery`'s own
    real-FK-pair recipient columns."""

    employee_id: uuid.UUID | None
    vendor_contact_id: uuid.UUID | None
    phone: str


def _unique_recipients(recipients: list[Recipient]) -> list[Recipient]:
    """One entry per person, first occurrence kept - e.g. a Supervisor who
    submitted the task is both an accountable member and a participant."""
    seen: set[tuple[uuid.UUID | None, uuid.UUID | None]] = set()
    unique = []
    for recipient in recipients:
        key = (recipient.employee_id, recipient.vendor_contact_id)
        if key not in seen:
            seen.add(key)
            unique.append(recipient)
    return unique


class WhatsAppProviderAdapter(Protocol):
    """Provider-agnostic send interface. A real adapter (Meta/WABA, etc.)
    implements this same shape; `MessageDispatchService` never depends on
    provider-specific details beyond this method."""

    def send(self, recipient_phone: str, template: str, payload: dict) -> ProviderSendResult: ...


class SandboxProviderAdapter:
    """Deterministic fake provider for infra testing - no real network
    call, no real credentials. Succeeds for any non-empty
    `recipient_phone`; fails with `failure_code='missing_phone'` when the
    phone is falsy, which is this unit's only controllable way to exercise
    the failure path without real network mocking."""

    provider_name = "sandbox"

    def send(self, recipient_phone: str, template: str, payload: dict) -> ProviderSendResult:
        if not recipient_phone:
            return ProviderSendResult(
                ok=False,
                failure_code="missing_phone",
                failure_reason="Recipient has no phone number on file.",
            )
        return ProviderSendResult(ok=True, provider_message_id=f"sandbox-{uuid.uuid4().hex}")


class MessageDispatchService:
    def __init__(self, db: Session, adapter: WhatsAppProviderAdapter | None = None):
        self.db = db
        self.adapter = adapter or SandboxProviderAdapter()

    # ---- recipient resolution -------------------------------------------

    def _resolve_pm_supervisor_recipients(self, project_id: uuid.UUID) -> list[Recipient]:
        rows = self.db.execute(
            select(V2ProjectMembership.employee_id, User.phone)
            .join(EmployeeProfile, EmployeeProfile.id == V2ProjectMembership.employee_id)
            .join(User, User.id == EmployeeProfile.user_id)
            .where(
                V2ProjectMembership.project_id == project_id,
                V2ProjectMembership.project_role.in_(_ACCOUNTABLE_ROLES),
                V2ProjectMembership.ends_at.is_(None),
                User.active.is_(True),
            )
        ).all()
        # Every active PM/Supervisor member is resolved to a Recipient
        # regardless of phone - see the module docstring's "recipient
        # resolution never silently drops..." note. A missing phone
        # becomes an explicit, queryable failed delivery instead of a
        # silent no-op.
        return [
            Recipient(employee_id=employee_id, vendor_contact_id=None, phone=phone or "")
            for employee_id, phone in rows
        ]

    def _resolve_all_project_members(self, project_id: uuid.UUID) -> list[Recipient]:
        """U1: every active project member regardless of `project_role` -
        follows `_resolve_pm_supervisor_recipients`'s exact shape, but with
        no `project_role` filter (only `ends_at IS NULL` and `User.active`),
        so its result is a strict superset of what a plain
        `_resolve_pm_supervisor_recipients` call for the same project would
        return. Used for the handful of `project`-aggregate event types
        (`_ALL_MEMBERS_PROJECT_EVENTS`) whose audience is "every project
        member", not just PM/Supervisor - see `_resolve_recipients`'s
        `project` branch for why this replaces rather than adds to that call
        for those event types."""
        rows = self.db.execute(
            select(V2ProjectMembership.employee_id, User.phone)
            .join(EmployeeProfile, EmployeeProfile.id == V2ProjectMembership.employee_id)
            .join(User, User.id == EmployeeProfile.user_id)
            .where(
                V2ProjectMembership.project_id == project_id,
                V2ProjectMembership.ends_at.is_(None),
                User.active.is_(True),
            )
        ).all()
        # Same resolve-then-fail-visibly discipline as
        # `_resolve_pm_supervisor_recipients`: a missing phone still becomes
        # a Recipient, surfacing as a queryable failed delivery rather than
        # a silent skip.
        return [
            Recipient(employee_id=employee_id, vendor_contact_id=None, phone=phone or "")
            for employee_id, phone in rows
        ]

    def _resolve_all_project_vendors(self, project_id: uuid.UUID) -> list[Recipient]:
        """U1: every vendor mapped to the project (`ProjectVendor`, R2),
        resolved to its primary contact via `_primary_vendor_contact_recipient`.
        A mapped vendor with no primary contact is skipped - same "not an
        error" precedent `_primary_vendor_contact_recipient` already
        documents (a genuinely unresolvable recipient, no row to construct).
        A project with no mapped vendors returns `[]`, not an error."""
        vendor_ids = self.db.scalars(
            select(ProjectVendor.vendor_id).where(
                ProjectVendor.project_id == project_id, ProjectVendor.ends_at.is_(None),
            )
        ).all()
        recipients: list[Recipient] = []
        for vendor_id in vendor_ids:
            recipient = self._primary_vendor_contact_recipient(vendor_id)
            if recipient is not None:
                recipients.append(recipient)
        return recipients

    def _primary_vendor_contact_recipient(self, vendor_id: uuid.UUID) -> Recipient | None:
        """Shared tail of vendor recipient resolution: given a `vendor_id`,
        find its primary `V2VendorContact` and build a `Recipient`. Used by
        both `_resolve_vendor_recipient` (payload-driven, `task.
        vendor_assigned`) and `_resolve_vendor_recipient_for_task`
        (lookup-driven, Phase 7's readiness/start/midday checks)."""
        contact = self.db.scalar(
            select(V2VendorContact).where(
                V2VendorContact.vendor_id == vendor_id,
                V2VendorContact.is_primary.is_(True),
            )
        )
        if contact is None:
            return None
        # As with PM/Supervisor resolution: resolve regardless of phone,
        # using phone falling back to whatsapp, falling back to "" - a
        # missing number surfaces as a failed delivery, not a silent skip.
        phone = contact.phone or contact.whatsapp or ""
        return Recipient(employee_id=None, vendor_contact_id=contact.id, phone=phone)

    def _contact_recipient(self, contact: V2VendorContact) -> Recipient:
        phone = contact.phone or contact.whatsapp or ""
        return Recipient(employee_id=None, vendor_contact_id=contact.id, phone=phone)

    def _vendor_task_recipients(self, vendor_id: uuid.UUID, contact_id: uuid.UUID | None) -> list[Recipient]:
        """A task's vendor audience: its point person (the contact named on
        the `TaskVendorAssignment`, when it still belongs to that vendor) and
        the vendor's primary contact, so the person doing the work hears
        about it and the vendor stays informed. One entry when they are the
        same person; primary only when no point person is set (the
        behaviour before point persons existed)."""
        recipients: list[Recipient] = []
        if contact_id is not None:
            contact = self.db.get(V2VendorContact, contact_id)
            if contact is not None and contact.vendor_id == vendor_id:
                recipients.append(self._contact_recipient(contact))
        primary = self._primary_vendor_contact_recipient(vendor_id)
        if primary is not None:
            recipients.append(primary)
        return _unique_recipients(recipients)

    def _resolve_vendor_task_event_recipients(self, event: OutboxEvent) -> list[Recipient]:
        """`task.vendor_assigned`/`task.vendor_unassigned`: the vendor from
        the payload plus the assignment's point person. The point person is
        read from the assignment row (current value), falling back to the
        payload's `contact_id` only if the row is gone, so clearing or
        changing the point person takes effect for messages not yet sent."""
        payload = event.payload or {}
        assignment = None
        if payload.get("assignment_id"):
            assignment = self.db.get(TaskVendorAssignment, uuid.UUID(payload["assignment_id"]))
        vendor_id_raw = payload.get("vendor_id") or (str(assignment.vendor_id) if assignment else None)
        if not vendor_id_raw:
            return []
        if assignment is not None:
            contact_id = assignment.contact_id
        else:
            contact_id = uuid.UUID(payload["contact_id"]) if payload.get("contact_id") else None
        return self._vendor_task_recipients(uuid.UUID(vendor_id_raw), contact_id)

    def _resolve_vendor_recipient(self, event: OutboxEvent) -> Recipient | None:
        """Called for `task.vendor_assigned`/`task.vendor_unassigned` and
        `project.vendor_removed`. Reads `vendor_id` directly off the payload
        (the shape `TaskVendorAssignmentService`/`ProjectVendorService`
        actually write - always includes a `vendor_id` key), with a
        fallback re-derivation via `assignment_id` for robustness against a
        future payload shape change.

        Deliberately does NOT go through `_resolve_all_project_vendors` (or
        any other "currently active" vendor query): by the time a removal/
        unassignment event dispatches, the departing vendor's mapping or
        assignment row already has `ends_at` set, so an "active vendors"
        query would exclude the very person this event needs to reach."""
        payload = event.payload or {}
        vendor_id_raw = payload.get("vendor_id")
        if not vendor_id_raw:
            assignment_id_raw = payload.get("assignment_id")
            if assignment_id_raw:
                assignment = self.db.get(TaskVendorAssignment, uuid.UUID(assignment_id_raw))
                if assignment is not None:
                    vendor_id_raw = str(assignment.vendor_id)
        if not vendor_id_raw:
            return None

        return self._primary_vendor_contact_recipient(uuid.UUID(vendor_id_raw))

    def _resolve_vendor_recipient_for_task(self, task: Task) -> list[Recipient]:
        """Lookup-driven vendor resolution for the vendor's day-before
        reminder (`task.prestart_warning`). Unlike `_resolve_vendor_recipient`,
        a reminder's payload (written by `TaskReminderService`) carries no
        vendor info at all, since the reminder sweep doesn't know per-task
        vendor assignment without querying for it.

        "Active" here mirrors `vendor_acknowledgement.py`'s
        `RESOLVED_ASSIGNMENT_STATUSES` framing in reverse: a
        `TaskVendorAssignment` is still "the vendor is involved" as long as
        it hasn't been explicitly `declined` or ended - `pending_ack` (not
        yet responded) and `acknowledged` (accepted) both count.

        A task can have several vendors: every one with a live assignment
        on THIS task is reached (each assignment's point person and its
        vendor's primary contact, see `_vendor_task_recipients`), and no
        other vendor on the project ever is. Returns `[]` (not an error)
        when the task has no active vendor assignment - "vendor not
        involved" is the normal case for most tasks."""
        assignments = self.db.scalars(
            select(TaskVendorAssignment)
            .where(
                TaskVendorAssignment.task_id == task.id,
                TaskVendorAssignment.status != "declined",
                TaskVendorAssignment.ends_at.is_(None),
            )
            .order_by(TaskVendorAssignment.created_at)
        ).all()
        recipients: list[Recipient] = []
        for assignment in assignments:
            recipients.extend(self._vendor_task_recipients(assignment.vendor_id, assignment.contact_id))
        return _unique_recipients(recipients)

    def _resolve_admin_recipients(self) -> list[Recipient]:
        """All active users with `role in (admin, super_admin)`. Deliberately
        "all admins" - there is no per-project Admin assignment anywhere in
        the schema (`V2ProjectMembership.project_role` cannot hold
        `'admin'`/`'super_admin'` - see the module docstring) to narrow this
        to project scope, so every project's `project_external_approval.*`
        event and every `task.approval_recorded` event notifies the same
        Admin set. This is a locked decision (plan Decisions section), not
        an oversight.

        Follows the same resolve-then-fail-visibly pattern as
        `_resolve_pm_supervisor_recipients`/`_resolve_vendor_recipient`: an
        Admin with no phone on file is still resolved to a `Recipient` and
        reaches the adapter, surfacing as an explicit `failed`/
        `missing_phone` delivery row rather than silently vanishing.
        """
        rows = self.db.execute(
            select(EmployeeProfile.id, User.phone)
            .join(User, User.id == EmployeeProfile.user_id)
            .where(User.role.in_((UserRole.admin, UserRole.super_admin)), User.active.is_(True))
        ).all()
        return [
            Recipient(employee_id=employee_id, vendor_contact_id=None, phone=phone or "")
            for employee_id, phone in rows
        ]

    def _resolve_gate_assignee_recipient(self, approval: ProjectExternalApproval) -> list[Recipient]:
        """Resolves a `project_external_approval` gate's own assignee
        (`assigned_to_user_id`) to a `Recipient`. Returns `[]` - a genuinely
        unresolvable recipient, skipped rather than resolved-then-failed,
        matching this module's own precedent for "no row to even construct"
        cases (see `_resolve_vendor_recipient`'s `None` returns) - when the
        gate has no assignee yet (`unassigned` status) or the assignee's
        `EmployeeProfile`/`User` link can't be found."""
        if approval.assigned_to_user_id is None:
            return []
        employee = self.db.scalar(
            select(EmployeeProfile).where(EmployeeProfile.user_id == approval.assigned_to_user_id)
        )
        if employee is None:
            return []
        user = self.db.get(User, approval.assigned_to_user_id)
        if user is None or not user.active:
            return []
        return [Recipient(employee_id=employee.id, vendor_contact_id=None, phone=user.phone or "")]

    def _resolve_role_recipients(self, project_id: uuid.UUID, roles: tuple[str, ...]) -> list[Recipient]:
        rows = self.db.execute(
            select(V2ProjectMembership.employee_id, User.phone)
            .join(EmployeeProfile, EmployeeProfile.id == V2ProjectMembership.employee_id)
            .join(User, User.id == EmployeeProfile.user_id)
            .where(
                V2ProjectMembership.project_id == project_id,
                V2ProjectMembership.project_role.in_(roles),
                V2ProjectMembership.ends_at.is_(None),
                User.active.is_(True),
            )
        ).all()
        return [Recipient(employee_id=employee_id, vendor_contact_id=None, phone=phone or "") for employee_id, phone in rows]

    def _resolve_reminder_audience(self, task: Task, event_type: str) -> list[Recipient]:
        """Reminders with their own audience (see
        `_REMINDER_AUDIENCES`), still limited to active project members."""
        audience = _REMINDER_AUDIENCES[event_type]
        recipients: list[Recipient] = []
        if "assignee" in audience:
            recipients.extend(self._resolve_internal_employee_recipient(task))
        if "supervisor" in audience or ("supervisor_if_unassigned" in audience and not recipients):
            recipients.extend(self._resolve_role_recipients(task.project_id, ("site_supervisor",)))
        if "pm" in audience:
            recipients.extend(self._resolve_role_recipients(task.project_id, ("project_manager",)))
        recipients = self._only_active_project_members(task.project_id, recipients)
        if "vendor" in audience:
            recipients.extend(self._resolve_vendor_recipient_for_task(task))
        return _unique_recipients(recipients)

    def _resolve_internal_employee_recipient(self, task: Task) -> list[Recipient]:
        """Resolves every active `TaskSupportAssignment` on `task` to its
        employee's `Recipient`. Scaffolded in Phase 1, wired up in Phase 7 -
        called for every event type in `_EMPLOYEE_ELIGIBLE_TASK_EVENTS`
        (the four daily-prompt events: readiness/start/midday/EOD)."""
        rows = self.db.execute(
            select(EmployeeProfile.id, User.phone)
            .join(User, User.id == EmployeeProfile.user_id)
            .join(TaskSupportAssignment, TaskSupportAssignment.employee_id == EmployeeProfile.id)
            .where(
                TaskSupportAssignment.task_id == task.id,
                TaskSupportAssignment.status == "active",
                User.active.is_(True),
            )
        ).all()
        return [
            Recipient(employee_id=employee_id, vendor_contact_id=None, phone=phone or "")
            for employee_id, phone in rows
        ]

    def _resolve_execution_participants(self, task: Task) -> list[Recipient]:
        """The people doing the work on `task`: every active support assignee
        plus whoever submitted it for review (e.g. a Supervisor who executed
        it themselves). They are told status changes and review outcomes, not
        only the PM/Supervisor."""
        recipients = self._resolve_internal_employee_recipient(task)
        submitter_user_id = latest_submitter_user_id(self.db, task.id)
        if submitter_user_id is not None:
            recipients.extend(self._resolve_user_id_recipient(submitter_user_id))
        return recipients

    def _submission_needs_admin_reviewer(self, task: Task, event: OutboxEvent) -> bool:
        """a submission's review request also goes
        to Admins when nobody on the project can act on it - for work, no
        active Supervisor/PM other than the submitter (who may not verify their
        own work); for an approval-gate task, no active PM. Admin keeps their
        existing authority either way; this only decides who is asked."""
        payload = event.payload or {}
        if event.event_type != "task.status_changed" or payload.get("target_status") != "submitted":
            return False
        if payload.get("cause") == "decision":
            return False
        roles = ("project_manager",) if task.task_kind == "approval_gate" else _ACCOUNTABLE_ROLES
        query = (
            select(V2ProjectMembership.id)
            .join(EmployeeProfile, EmployeeProfile.id == V2ProjectMembership.employee_id)
            .join(User, User.id == EmployeeProfile.user_id)
            .where(
                V2ProjectMembership.project_id == task.project_id,
                V2ProjectMembership.project_role.in_(roles),
                V2ProjectMembership.ends_at.is_(None),
                User.active.is_(True),
            )
        )
        submitter = payload.get("submitted_by") or payload.get("actor_user_id")
        if submitter and task.task_kind != "approval_gate":
            query = query.where(User.id != uuid.UUID(str(submitter)))
        return self.db.scalar(query.limit(1)) is None

    def _approval_needs_admin(self, task: Task, event: OutboxEvent) -> bool:
        """a class_a verification opens the PM
        approval step. If no PM may approve it - none on the project, or the
        only one verified as a fallback and so may not also approve - the
        request goes to Admins. If no Admin may either, the state is logged
        explicitly (the ineligible PM's own message says so too) rather than
        the request silently reaching nobody who can act."""
        payload = event.payload or {}
        if event.event_type != "task.verification_recorded" or payload.get("decision") != "verified":
            return False
        if task.task_kind == "approval_gate" or task.task_class != "class_a":
            return False
        approvals = TaskApprovalService(self.db)
        if approvals.eligible_pm_user_ids(task):
            return False
        if not approvals.has_eligible_admin(task):
            logger.warning(
                "no_eligible_approver: task %s (project %s) is verified and awaiting approval, "
                "but no PM or Admin other than the fallback verifier can approve it.",
                task.original_code, task.project_id,
            )
        return True

    def _only_active_project_members(self, project_id: uuid.UUID, recipients: list[Recipient]) -> list[Recipient]:
        """Task messages reach only people still on the project: an active
        user with an active membership. Vendor
        contacts are resolved by their own rules and pass through unchanged."""
        member_employee_ids = set(self.db.scalars(
            select(V2ProjectMembership.employee_id)
            .join(EmployeeProfile, EmployeeProfile.id == V2ProjectMembership.employee_id)
            .join(User, User.id == EmployeeProfile.user_id)
            .where(
                V2ProjectMembership.project_id == project_id,
                V2ProjectMembership.ends_at.is_(None),
                User.active.is_(True),
            )
        ))
        return [r for r in recipients if r.employee_id is None or r.employee_id in member_employee_ids]

    def _resolve_payload_employee_recipient(self, event: OutboxEvent, key: str) -> list[Recipient]:
        """Resolves the `EmployeeProfile` id stored under `payload[key]` to a
        `Recipient`. `[]` when the key is missing/null or the employee can't
        be found - same skip-not-fail precedent as `_resolve_user_recipient`."""
        employee_id_raw = (event.payload or {}).get(key)
        if not employee_id_raw:
            return []
        employee = self.db.get(EmployeeProfile, uuid.UUID(str(employee_id_raw)))
        if employee is None:
            return []
        user = self.db.get(User, employee.user_id)
        if user is None or not user.active:
            return []
        return [Recipient(employee_id=employee.id, vendor_contact_id=None, phone=user.phone or "")]

    def _resolve_user_id_recipient(self, user_id_raw: object) -> list[Recipient]:
        """Resolves one `User.id` (as stored in an event payload) to that
        user's employee `Recipient`. `[]` when the id is missing or has no
        active `EmployeeProfile`/`User` - same skip-not-fail precedent as
        `_resolve_user_recipient`."""
        if not user_id_raw:
            return []
        user_id = uuid.UUID(str(user_id_raw))
        employee = self.db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == user_id))
        user = self.db.get(User, user_id)
        if employee is None or user is None or not user.active:
            return []
        return [Recipient(employee_id=employee.id, vendor_contact_id=None, phone=user.phone or "")]

    def _resolve_user_recipient(self, event: OutboxEvent) -> list[Recipient]:
        """U13: resolves a `user`-aggregate event (`user.created`/
        `user.offboarded`) straight to the one `User` named by the payload's
        `user_id` - the affected user themselves, never the actor who
        performed the invite/offboard action. Single-recipient resolution,
        mirroring `_resolve_gate_assignee_recipient`'s shape for "resolve
        exactly one specific person": `[]` (skipped, not resolved-then-
        failed) when `user_id` is missing from the payload or the user has
        no `EmployeeProfile`/`User` row to resolve - a genuinely
        unresolvable recipient, same precedent as the gate resolver's
        `unassigned`/missing-link cases.

        A resolvable user with no phone on file is still returned as a
        `Recipient` (phone `""`) - same resolve-then-fail-visibly
        discipline as every other resolver in this module: a missing phone
        surfaces as an explicit `failed`/`missing_phone` delivery, not a
        silent skip."""
        user_id_raw = (event.payload or {}).get("user_id")
        if not user_id_raw:
            return []
        user_id = uuid.UUID(user_id_raw)
        employee = self.db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == user_id))
        if employee is None:
            return []
        user = self.db.get(User, user_id)
        if user is None:
            return []
        return [Recipient(employee_id=employee.id, vendor_contact_id=None, phone=user.phone or "")]

    def _resolve_command_actor_recipient(self, event: OutboxEvent) -> list[Recipient]:
        """U15: resolves a `gate_command_confirmation`-aggregate event
        (the six `gate_confirmation.*` types) straight to the one `User`
        named by the payload's `actor_user_id` - the employee/Admin who
        actually sent the WhatsApp gate command being confirmed, never
        Admin as a fixed role-based set the way `project_external_approval.*`
        events resolve them via `_resolve_admin_recipients`. Same
        single-recipient shape as `_resolve_user_recipient` (U13), keyed on
        `actor_user_id` instead of `user_id` since this aggregate has no
        `user`-shaped payload of its own: `[]` (skipped, not resolved-then-
        failed) when `actor_user_id` is missing or unresolvable, same
        precedent as `_resolve_user_recipient`'s own missing-link cases.

        A resolvable actor with no phone on file is still returned as a
        `Recipient` (phone `""`) - same resolve-then-fail-visibly
        discipline as every other resolver in this module: a missing phone
        surfaces as an explicit `failed`/`missing_phone` delivery, not a
        silent skip."""
        actor_user_id_raw = (event.payload or {}).get("actor_user_id")
        if not actor_user_id_raw:
            return []
        actor_user_id = uuid.UUID(actor_user_id_raw)
        employee = self.db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == actor_user_id))
        if employee is None:
            return []
        user = self.db.get(User, actor_user_id)
        if user is None:
            return []
        return [Recipient(employee_id=employee.id, vendor_contact_id=None, phone=user.phone or "")]

    def _employee_id_for_user(self, user_id_raw: object) -> uuid.UUID | None:
        if not user_id_raw:
            return None
        try:
            user_id = uuid.UUID(str(user_id_raw))
        except (ValueError, TypeError):
            return None
        return self.db.scalar(select(EmployeeProfile.id).where(EmployeeProfile.user_id == user_id))

    def _audience(self, event: OutboxEvent, recipient: Recipient) -> str:
        """Which version of an event's message this recipient gets (see
        `message_templates.V2_AUDIENCE_TEMPLATES`): "vendor", an external
        approval's "assignee" / "previous_assignee", "self" for the employee
        a project.member_added is about, otherwise "staff"."""
        if recipient.vendor_contact_id is not None:
            return "vendor"
        payload = event.payload or {}
        if event.aggregate_type == "project_external_approval":
            approval = self.db.get(ProjectExternalApproval, event.aggregate_id)
            if approval is not None and recipient.employee_id == self._employee_id_for_user(approval.assigned_to_user_id):
                return "assignee"
            if recipient.employee_id == self._employee_id_for_user(payload.get("previous_assignee_id")):
                return "previous_assignee"
        if event.event_type == "project.member_added" and str(recipient.employee_id) == str(payload.get("employee_id")):
            return "self"
        return "staff"

    def _admin_employee_ids(self, recipients: list[Recipient]) -> set[uuid.UUID]:
        employee_ids = {r.employee_id for r in recipients if r.employee_id is not None}
        if not employee_ids:
            return set()
        return set(self.db.scalars(
            select(EmployeeProfile.id)
            .join(User, User.id == EmployeeProfile.user_id)
            .where(EmployeeProfile.id.in_(employee_ids), User.role.in_(_ADMIN_USER_ROLES))
        ))

    def _hold_back_admins(self, recipients: list[Recipient], keep: set[uuid.UUID]) -> list[Recipient]:
        """Drops every Admin/Super Admin recipient except those in `keep`
        (employee ids the message is personally for, or who must act on it).
        Admins hear about everything else in the 5 PM urgent digest."""
        admin_ids = self._admin_employee_ids(recipients) - keep
        return [r for r in recipients if r.employee_id not in admin_ids]

    def _admin_action_needed(self, task: Task, event: OutboxEvent) -> bool:
        """A task request that only an Admin can act on right now - see
        `_submission_needs_admin_reviewer` / `_approval_needs_admin`."""
        return self._submission_needs_admin_reviewer(task, event) or self._approval_needs_admin(task, event)

    def _resolve_recipients(self, event: OutboxEvent) -> list[Recipient]:
        """Everyone this event's message goes to, after holding back Admins
        and Super Admins (see the module docstring)."""
        if event.aggregate_type in _PERSONAL_AGGREGATES:
            return self._resolve_event_recipients(event)
        if event.event_type == ADMIN_DIGEST_EVENT:
            return self._resolve_admin_recipients()
        keep: set[uuid.UUID] = set()
        recipients = self._resolve_event_recipients(event, keep)
        return self._hold_back_admins(recipients, keep)

    def _resolve_event_recipients(self, event: OutboxEvent, keep: set[uuid.UUID] | None = None) -> list[Recipient]:
        """The event's audience before Admins are held back. Adds to `keep`
        the employee ids who must still hear about it even if they are an
        Admin: Admins asked to act, and a gate's named assignee."""
        keep = set() if keep is None else keep
        recipients: list[Recipient] = []
        if event.aggregate_type == "task":
            task = self.db.get(Task, event.aggregate_id)
            if task is None:
                return []
            if event.event_type in _REMINDER_AUDIENCES:
                return self._resolve_reminder_audience(task, event.event_type)
            recipients.extend(self._resolve_pm_supervisor_recipients(task.project_id))
            if event.event_type in ("task.vendor_assigned", "task.vendor_unassigned"):
                recipients.extend(self._resolve_vendor_task_event_recipients(event))
            if event.event_type in _EMPLOYEE_ELIGIBLE_TASK_EVENTS:
                recipients.extend(self._resolve_internal_employee_recipient(task))
            if event.event_type in _SUPPORT_ASSIGNMENT_EMPLOYEE_KEYS:
                # The employee being assigned/ended must hear about it
                # themselves, not only their PM/Supervisor. Resolved from the
                # payload (not active TaskSupportAssignment rows), since an
                # ended assignment is already inactive by dispatch time.
                for key in _SUPPORT_ASSIGNMENT_EMPLOYEE_KEYS[event.event_type]:
                    for recipient in self._resolve_payload_employee_recipient(event, key):
                        if all(r.employee_id != recipient.employee_id for r in recipients):
                            recipients.append(recipient)
            if event.event_type == "task.blocker_resolved":
                # whoever reported the blocker is told
                # it was resolved (still subject to the active-member filter).
                recipients.extend(self._resolve_user_id_recipient((event.payload or {}).get("reported_by")))
            if event.event_type == "task.delay_recorded":
                # A delay must reach everyone actually working this task, not
                # just its PM/Supervisor: any Internal Employee support-
                # assigned to it. Vendors are not told (vendor message rule).
                recipients.extend(self._resolve_internal_employee_recipient(task))
            if event.event_type in _EXECUTION_OUTCOME_EVENTS:
                recipients.extend(self._resolve_execution_participants(task))
            v2_rescheduled = settings.whatsapp_templates_v2 and event.event_type == "task.rescheduled"
            if v2_rescheduled:
                # New dates matter to whoever does the work: the assigned
                # employees, and the vendor (vendor_task_dates_changed).
                recipients.extend(self._resolve_internal_employee_recipient(task))
            recipients = self._only_active_project_members(task.project_id, recipients)
            if v2_rescheduled:
                recipients.extend(self._resolve_vendor_recipient_for_task(task))
            if event.event_type == "task.added":
                # Whoever added the task already knows about it.
                adder = self._resolve_user_id_recipient((event.payload or {}).get("added_by"))
                adder_ids = {r.employee_id for r in adder}
                recipients = [r for r in recipients if r.employee_id not in adder_ids]
            if self._admin_action_needed(task, event):
                # Nobody on the project can act on this, so Admins are asked
                # straight away (added after the membership filter: Admin has
                # no project membership).
                admins = self._resolve_admin_recipients()
                recipients.extend(admins)
                keep.update(r.employee_id for r in admins)
            recipients = _unique_recipients(recipients)
        elif event.aggregate_type == "project":
            if event.event_type == "project.vendor_removed":
                # Deliberately NOT the default PM/Supervisor-only branch
                # below: this event's only intended recipient is the vendor
                # being removed (product decision - no team-wide notice for
                # a vendor removal). Resolved straight from the payload, not
                # `_resolve_all_project_vendors`, since that query excludes
                # this vendor the moment its mapping's `ends_at` is set.
                vendor_recipient = self._resolve_vendor_recipient(event)
                if vendor_recipient is not None:
                    recipients.append(vendor_recipient)
            elif event.event_type in _ALL_MEMBERS_PROJECT_EVENTS:
                # Branch, not addition: `_resolve_all_project_members`'s
                # result already includes every PM/Supervisor
                # `_resolve_pm_supervisor_recipients` would have found, so
                # calling both here would resolve PM/Supervisor twice -
                # risking a real duplicate send if a retry pass re-resolves
                # a first attempt that failed (see `_ALL_MEMBERS_PROJECT_EVENTS`'s
                # comment).
                recipients.extend(self._resolve_all_project_members(event.aggregate_id))
                # Vendors hear only about their own project assignment: every
                # mapped vendor on activation, and only the vendor just
                # mapped on `project.vendor_mapped` - never team news.
                if event.event_type == "project.activated":
                    recipients.extend(self._resolve_all_project_vendors(event.aggregate_id))
                elif event.event_type == "project.vendor_mapped":
                    vendor_recipient = self._resolve_vendor_recipient(event)
                    if vendor_recipient is not None:
                        recipients.append(vendor_recipient)
            else:
                recipients.extend(self._resolve_pm_supervisor_recipients(event.aggregate_id))
            recipients = self._only_active_project_members(event.aggregate_id, recipients)
            recipients = _unique_recipients(recipients)
        elif event.aggregate_type == "project_external_approval":
            approval = self.db.get(ProjectExternalApproval, event.aggregate_id)
            if approval is None:
                return []
            recipients.extend(self._resolve_gate_assignee_recipient(approval))
            if event.event_type in _GATE_PREVIOUS_ASSIGNEE_EVENTS:
                for recipient in self._resolve_user_id_recipient((event.payload or {}).get("previous_assignee_id")):
                    if all(r.employee_id != recipient.employee_id for r in recipients):
                        recipients.append(recipient)
            # The gate is personally theirs, even if they are an Admin.
            keep.update(r.employee_id for r in recipients)
            if event.event_type in _ADMIN_ACTION_EVENTS:
                # Submitted for decision: only an Admin may decide a gate.
                admins = self._resolve_admin_recipients()
                for recipient in admins:
                    if all(r.employee_id != recipient.employee_id for r in recipients):
                        recipients.append(recipient)
                keep.update(r.employee_id for r in admins)
        elif event.aggregate_type == "user":
            # U13: `user.created`/`user.offboarded` - single-recipient,
            # resolving straight to the affected user themselves (R13), not
            # any role-based set.
            recipients.extend(self._resolve_user_recipient(event))
        elif event.aggregate_type == "gate_command_confirmation":
            # U15: the six `gate_confirmation.*` events - single-recipient,
            # resolving straight back to whoever sent the WhatsApp gate
            # command (`payload["actor_user_id"]`), never Admin. Distinct
            # from the `project_external_approval` branch above, which
            # resolves the gate's assignee plus Admin for U5's Admin-facing
            # `.accepted`/`.declined` events - those are unaffected by this
            # branch and keep notifying Admin exactly as today.
            recipients.extend(self._resolve_command_actor_recipient(event))
        elif event.aggregate_type == "material_order":
            # A material order (app/services/materials.py): the order and its
            # cancellation go to the vendor's primary contact only; the
            # vendor's answer goes to the project's PM and Supervisor.
            payload = event.payload or {}
            project_id = uuid.UUID(payload["project_id"]) if payload.get("project_id") else None
            if event.event_type in VENDOR_ORDER_EVENTS:
                vendor_id = payload.get("vendor_id")
                if vendor_id:
                    recipients.extend(self._vendor_task_recipients(uuid.UUID(vendor_id), None))
            elif event.event_type in STAFF_ORDER_EVENTS and project_id is not None:
                recipients.extend(self._resolve_pm_supervisor_recipients(project_id))
                recipients = self._only_active_project_members(project_id, recipients)
            recipients = _unique_recipients(recipients)
        elif event.aggregate_type == "vendor_reply":
            # `vendor_reply.*`: the answer to a vendor contact's own WhatsApp
            # message, back to that contact only (blacklisted or not - they
            # messaged us and should know what happened).
            contact = self.db.get(V2VendorContact, event.aggregate_id)
            if contact is not None:
                recipients.append(self._contact_recipient(contact))
        elif event.aggregate_type == "vendor_contact":
            # `vendor_contact.created` (welcome): the contact just added, and
            # nobody else. A blacklisted vendor's contacts are not welcomed.
            contact = self.db.get(V2VendorContact, event.aggregate_id)
            vendor = self.db.get(V2Vendor, contact.vendor_id) if contact is not None else None
            if contact is not None and vendor is not None and vendor.status != "blacklisted":
                recipients.append(self._contact_recipient(contact))
        return recipients

    def _send_time_fields(self, event: OutboxEvent, spec: TemplateSpec, recipient: Recipient | None = None) -> dict:
        """Template fields that must not be stored and so are made per send
        attempt: the welcome message's one-time set-password token. Each
        attempt mints a new token, which revokes the previous unused one."""
        if settings.whatsapp_templates_v2:
            fields = message_fields(
                self.db, event.event_type, event.payload or {},
                recipient_employee_id=recipient.employee_id if recipient else None,
                recipient_vendor_contact_id=recipient.vendor_contact_id if recipient else None,
            )
        else:
            fields = template_fields(self.db, event.payload or {})
        if spec.url_button_field == "setup_token":
            fields["setup_token"] = mint_token(self.db, uuid.UUID((event.payload or {})["user_id"]))
        if spec.header_document and (event.payload or {}).get("items_pdf_key"):
            # A fresh link per attempt: Meta fetches the PDF when it sends.
            fields["items_pdf_link"] = evidence_storage.signed_url(event.payload["items_pdf_key"], 6 * 3600)
        return fields

    # ---- delivery -----------------------------------------------------

    def _existing_delivery(self, event_id: uuid.UUID, recipient: Recipient, template: str) -> MessageDelivery | None:
        stmt = select(MessageDelivery).where(
            MessageDelivery.outbox_event_id == event_id,
            MessageDelivery.template == template,
        )
        if recipient.employee_id is not None:
            stmt = stmt.where(
                MessageDelivery.recipient_employee_id == recipient.employee_id,
                MessageDelivery.recipient_vendor_contact_id.is_(None),
            )
        else:
            stmt = stmt.where(
                MessageDelivery.recipient_vendor_contact_id == recipient.vendor_contact_id,
                MessageDelivery.recipient_employee_id.is_(None),
            )
        return self.db.scalar(stmt)

    def _is_offboarded_employee(self, recipient: Recipient) -> bool:
        if recipient.employee_id is None:
            return False
        active = self.db.scalar(
            select(User.active)
            .join(EmployeeProfile, EmployeeProfile.user_id == User.id)
            .where(EmployeeProfile.id == recipient.employee_id)
        )
        return active is False

    def _dispatch_to_recipient(self, event: OutboxEvent, recipient: Recipient, spec: TemplateSpec) -> None:
        template = spec.meta_template_name
        delivery = self._existing_delivery(event.id, recipient, template)
        if delivery is not None and delivery.status in _SUCCEEDED_STATUSES:
            return  # already succeeded - no re-send

        if delivery is None:
            delivery = MessageDelivery(
                outbox_event_id=event.id,
                recipient_employee_id=recipient.employee_id,
                recipient_vendor_contact_id=recipient.vendor_contact_id,
                recipient_phone=recipient.phone,
                template=template,
                status="queued",
                attempt_count=0,
            )
            self.db.add(delivery)
            try:
                self.db.flush()
            except IntegrityError:
                # Lost a race against a concurrent dispatch pass that already
                # inserted the same (event, recipient, template) delivery -
                # `uq_v2_message_deliveries_event_recipient_template` caught
                # it. Benign: roll back our half-started insert and fall back
                # to the row the other pass already committed, same as if
                # `_existing_delivery` above had found it in the first place.
                self.db.rollback()
                delivery = self._existing_delivery(event.id, recipient, template)
                if delivery is None or delivery.status in _SUCCEEDED_STATUSES:
                    return

        # An offboarded employee gets nothing further - checked at send time,
        # so queued or parked deliveries stop too. Recorded as an unreachable
        # failure: it is never retried unless the account is restored. The one
        # exception is the offboarding notice itself (R13), addressed to them.
        if event.event_type != "user.offboarded" and self._is_offboarded_employee(recipient):
            delivery.status = "failed"
            delivery.failure_code = "recipient_offboarded"
            delivery.failure_reason = "Recipient's account is offboarded."
            self.db.flush()
            return

        if delivery.status == "failed" and (
            delivery.failure_code in _PERMANENT_FAILURE_CODES or delivery.attempt_count >= _MAX_DELIVERY_ATTEMPTS
        ):
            # Given up on: this event was re-selected for another recipient's
            # retry - see `_select_events`.
            return
        if delivery.status == "failed" and delivery.failure_code in _UNREACHABLE_FAILURE_CODES:
            if not recipient.phone:
                # Still unreachable: this event was re-selected for another
                # recipient's retry - don't burn an attempt on this one.
                return

        # Refresh the denormalized snapshot on every attempt (including a
        # retry) so it reflects the number this specific attempt targeted.
        delivery.recipient_phone = recipient.phone
        delivery.channel = "whatsapp"
        delivery.status = "sending"
        delivery.attempt_count += 1

        # Merge `components` into a copy of the event payload rather than
        # mutating `event.payload` itself - the outbox row's payload is the
        # durable record of what happened; `components` is dispatch-time
        # rendering derived from it, not part of that record.
        fields = self._send_time_fields(event, spec, recipient)
        if spec.session_text:
            send_payload = {"text": render_session_text(spec, fields)}
        else:
            components = render_components(spec, fields)
            send_payload = {**(event.payload or {}), "components": components, "language_code": spec.language}

        delivery.provider = getattr(self.adapter, "provider_name", "sandbox")
        result = self.adapter.send(recipient_phone=recipient.phone, template=template, payload=send_payload)
        if result.ok:
            delivery.status = "sent"
            delivery.provider_message_id = result.provider_message_id
            delivery.failure_code = None
            delivery.failure_reason = None
        else:
            delivery.status = "failed"
            delivery.failure_code = result.failure_code
            delivery.failure_reason = result.failure_reason
        self.db.flush()

    # ---- entry point ------------------------------------------------

    @staticmethod
    def _recipient_reachable():
        """SQL condition (correlated to `MessageDelivery`): the delivery's
        recipient now has a WhatsApp number on file. Mirrors what
        `_dispatch_to_recipient` would send to."""
        employee_reachable = (
            select(EmployeeProfile.id)
            .join(User, User.id == EmployeeProfile.user_id)
            .where(
                EmployeeProfile.id == MessageDelivery.recipient_employee_id,
                # Offboarded: nothing is sent to them, so nothing to retry.
                User.active.is_(True),
                func.coalesce(User.phone, "") != "",
            )
            .exists()
        )
        vendor_reachable = (
            select(V2VendorContact.id)
            .where(
                V2VendorContact.id == MessageDelivery.recipient_vendor_contact_id,
                or_(func.coalesce(V2VendorContact.phone, "") != "",
                    func.coalesce(V2VendorContact.whatsapp, "") != ""),
            )
            .exists()
        )
        return or_(employee_reachable, vendor_reachable)

    def _select_events(self, limit: int) -> list[OutboxEvent]:
        """New (`pending`) events first, oldest first; any remaining batch
        capacity goes to retries (`dispatched` events that still have a
        retryable failed delivery).

        A failure for an unreachable recipient (`_UNREACHABLE_FAILURE_CODES`)
        is only retryable once that recipient is reachable again (e.g. a
        phone number was added), so it neither retries every pass forever nor takes
        batch space. A permanent failure (`_PERMANENT_FAILURE_CODES`) or a
        delivery that already used `_MAX_DELIVERY_ATTEMPTS` is never retried. Retries are ordered by their fewest attempts, then
        oldest, so deliveries that keep failing for other reasons (hundreds
        of attempts) never crowd out a recipient who just became reachable
        or failed once."""
        pending = list(
            self.db.scalars(
                select(OutboxEvent)
                .where(OutboxEvent.status == "pending")
                .order_by(OutboxEvent.created_at)
                .limit(limit)
            ).all()
        )
        remaining = limit - len(pending)
        if remaining <= 0:
            return pending
        retryable = (
            select(
                MessageDelivery.outbox_event_id.label("event_id"),
                func.min(MessageDelivery.attempt_count).label("fewest_attempts"),
            )
            .where(
                MessageDelivery.status == "failed",
                MessageDelivery.attempt_count < _MAX_DELIVERY_ATTEMPTS,
                or_(
                    MessageDelivery.failure_code.is_(None),
                    MessageDelivery.failure_code.not_in(_PERMANENT_FAILURE_CODES),
                ),
                or_(
                    MessageDelivery.failure_code.is_(None),
                    MessageDelivery.failure_code.not_in(_UNREACHABLE_FAILURE_CODES),
                    self._recipient_reachable(),
                ),
            )
            .group_by(MessageDelivery.outbox_event_id)
            .subquery()
        )
        retries = list(
            self.db.scalars(
                select(OutboxEvent)
                .join(retryable, retryable.c.event_id == OutboxEvent.id)
                .where(OutboxEvent.status == "dispatched")
                .order_by(retryable.c.fewest_attempts, OutboxEvent.created_at)
                .limit(remaining)
            ).all()
        )
        return pending + retries

    def process_pending(self, limit: int = 50) -> int:
        """Processes up to `limit` outbox events (pending, plus dispatched
        events still carrying a failed delivery - see module docstring).
        Commits once per event so a crash mid-loop across recipients never
        leaves an event half-processed and uncommitted; re-running
        `process_pending()` afterward is safe because of the existing-row
        check in `_dispatch_to_recipient`. Returns the number of events
        processed in this call."""
        events = self._select_events(limit)
        for event in events:
            for recipient in self._resolve_recipients(event):
                spec = pick_item_variant(event.event_type, resolve_for(event.event_type, self._audience(event, recipient)), event.payload or {})
                if spec is None:
                    continue  # this audience gets nothing for this event
                self._dispatch_to_recipient(event, recipient, spec)
            event.status = "dispatched"
            self.db.add(event)
            self.db.commit()
        return len(events)
