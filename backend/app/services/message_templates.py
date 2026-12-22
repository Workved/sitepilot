"""Phase 1 (1a): template-name registry (fixes the doc's own template-naming
rule being violated by `message_dispatch.py` sending
`template = event.event_type` straight to the WhatsApp provider - an internal
event-type string like `task.status_changed`, not a Meta-approved template
name, was never a valid `template.name` for the Graph API call
`MetaCloudApiAdapter` makes).

`TEMPLATE_REGISTRY` maps every `event_type` string this codebase's services
currently emit (via `OutboxService.emit(event_type=...)` - see each
`app.services.*` module for the emit call site) to the Meta template it
should render as. Names are chosen to align with the WhatsApp Operating
Model doc's own template names where a clear 1:1 mapping exists; where the
doc has no per-transition template (e.g. every `task.status_changed`
transition sharing one message shape), a sensible generic name is used
instead and flagged below.

Unmapped/unknown event types fall back to `DEFAULT_TEMPLATE` - logged, never
raising, and never leaking the raw internal event-type string out as if it
were a real template name (a stray/renamed event type must degrade to a
generic notification, not silently break dispatch or expose internals to
the WhatsApp provider).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TemplateSpec:
    """One event type's WhatsApp template binding.

    `variable_order` names the `OutboxEvent.payload` keys to render into the
    Meta template's body parameters, in the order the approved template's
    placeholders expect them (`{{1}}`, `{{2}}`, ...) - see `render_components`.
    It may also name the readable keys `whatsapp_template_fields` derives at
    dispatch time (`task_label`, `project_name`, `*_label`, `*_ref`).

    The starter templates' exact Meta body text lives in
    `WHATSAPP_TEMPLATES.md` (repo root); a change to one of their
    `variable_order` tuples means a template change in Meta too.
    """

    meta_template_name: str
    language: str
    variable_order: tuple[str, ...]
    # Field rendered into the template's URL button (the dynamic suffix
    # after the URL fixed in Meta), or None for no button. The URL button
    # comes after any quick-reply buttons.
    url_button_field: str | None = None
    # One payload per quick-reply button, in button order, formatted with
    # the message's fields (e.g. "ACCEPT {assignment_ref}"). Meta sends the
    # payload back when the button is tapped and the webhook reads it as if
    # it had been typed, so a tap runs the same command as a typed reply.
    quick_reply_payloads: tuple[str, ...] = ()
    # A free-form text reply instead of a template, formatted with the
    # message's fields. Only for replies to someone who has just messaged
    # us: WhatsApp allows free-form text (no Meta approval, no charge) only
    # within 24 hours of the person's last message. `meta_template_name`
    # then only labels the delivery row.
    session_text: str | None = None
    # Field rendered into the template's text header (`{{1}}`), or None for
    # a template without a header variable. The v2 templates' header is
    # "Project: {{1}}", filled with the project name.
    header_field: str | None = None
    # A PDF header instead (a long material order's full item list):
    # `items_pdf_link` is signed at send time, see message_dispatch.
    header_document: bool = False

    @property
    def is_placeholder(self) -> bool:
        return is_placeholder_template(self.meta_template_name)


def is_placeholder_template(template_name: str | None) -> bool:
    """Returns True when `template_name` is an unapproved `TBD_` placeholder
    identifier awaiting Meta Business Manager creation/approval."""
    return bool(template_name and template_name.startswith("TBD_"))


DEFAULT_TEMPLATE = TemplateSpec("generic_notification", "en", ())

# WhatsApp gate workflow plan (U14, KTD14): every new event type below is
# registered with a `TBD_<event_name>` placeholder `meta_template_name` and
# the correct `variable_order` only - no literal template body copy exists
# anywhere in this codebase, blocked on management/Meta approval (tracked in
# `todo.md` at the repo root). `grep -rn "TBD_" backend/app/services/message_templates.py`
# finds every entry still needing a real, approved template name.


TEMPLATE_REGISTRY: dict[str, TemplateSpec] = {
    # ---- task events ---------------------------------------------------
    "task.status_changed": TemplateSpec(
        # No doc template maps 1:1 to every individual transition - one
        # generic status-update template covers all of them.
        "task_status_update", "en",
        ("project_name", "task_label", "before_status_label", "target_status_label", "reason"),
    ),
    "task.verification_recorded": TemplateSpec(
        "task_verification_recorded", "en", ("task_id", "decision", "remarks", "decision_mode"),
    ),
    "task.approval_recorded": TemplateSpec(
        "task_approval_decision", "en", ("task_label", "project_name", "decision_label", "remarks"),
    ),
    "task.blocker_created": TemplateSpec(
        "task_blocker_alert", "en", ("task_label", "project_name", "type_label", "description"),
    ),
    "task.blocker_resolved": TemplateSpec(
        "task_blocker_resolved", "en", ("task_id", "resolved_by"),
    ),
    "task.delay_recorded": TemplateSpec(
        "task_delay_recorded", "en", ("task_label", "project_name", "impact_days", "responsibility_type_label"),
    ),
    "task.support_assigned": TemplateSpec(
        "task_support_assigned", "en", ("task_id", "employee_id", "responsibility"),
    ),
    "task.support_ended": TemplateSpec(
        # Non-doc event type (doc doesn't distinguish "support ended" from
        # "support reassigned") - mapped to the nearest doc-aligned name,
        # flagged for later product review per the plan's Decisions section.
        "task_support_ended", "en", ("task_id", "previous_employee_id", "replacement_employee_id", "reason_code"),
    ),
    "task.evidence_submitted": TemplateSpec(
        "task_evidence_submitted", "en", ("task_id", "update_type"),
    ),
    "task.vendor_assigned": TemplateSpec(
        "task_vendor_assigned", "en", ("task_label", "project_name", "assignment_ref"),
    ),
    "task.vendor_responded": TemplateSpec(
        # A vendor answered a job on WhatsApp (ACCEPT / DECLINE / CLARIFY),
        # told to the project's PM and Supervisor. Template not created in
        # Meta for v1 (v2 sends `assignment_response_notice`).
        "TBD_assignment_response", "en", ("response_label", "task_label", "vendor_label", "note"),
    ),
    "task.vendor_unassigned": TemplateSpec(
        "TBD_task_vendor_unassigned", "en", ("task_id", "vendor_id", "reason"),
    ),
    "task.readiness_declared": TemplateSpec(
        # Non-doc event type (Phase 3 advisory overlay table, not a doc
        # workflow) - mapped to the nearest doc-aligned name, flagged for
        # later product review per the plan's Decisions section.
        "task_readiness_declared", "en", ("task_id", "status", "note"),
    ),
    "task.added": TemplateSpec(
        # New event: a task added to a project after it was created. Needs
        # its own approved Meta template before WhatsApp can send it.
        "task_added", "en", ("task_id", "planned_start_date", "planned_end_date", "reason"),
    ),
    "task.rescheduled": TemplateSpec(
        # Plan Phase 4: no doc template covers a planned-date replan
        # specifically - the closest doc-aligned name is used, flagged for
        # later product review per the plan's Decisions section.
        "task_rescheduled", "en", ("task_id", "planned_start_date", "planned_end_date", "reason"),
    ),
    "task.eod_followup_required": TemplateSpec(
        # Plan Phase 6: emitted by `EscalationService.sweep_task_followups`
        # for a task whose "no update since SLA cutoff" condition is true.
        "task_eod_followup_required", "en", ("task_id", "lifecycle_status", "update_sla_hours"),
    ),
    "task.completion_followup_required": TemplateSpec(
        # Plan Phase 6: registered ahead of emission - the plan lists this
        # as a distinct event type for a later refinement of the followup
        # sweep. No sweep method emits it yet in this dispatch.
        "task_completion_followup_required", "en", ("task_id", "lifecycle_status"),
    ),
    "task.escalated_to_admin": TemplateSpec(
        # Plan Phase 6: emitted by `EscalationService.sweep_task_escalations`
        # once a `followup`-stage tracking row has stayed open >= 6h and the
        # task is still stale on live re-check. Goes to the PM/Supervisor;
        # Admins see it in the 5 PM urgent digest instead.
        "task_escalated_to_admin", "en", ("task_id", "lifecycle_status", "update_sla_hours"),
    ),
    "task.readiness_check": TemplateSpec(
        # Plan Phase 6 (second half): emitted by
        # `DailyTaskPromptsService.emit_readiness_checks` the day before
        # `planned_start_date` for a task not yet started.
        "task_readiness_check", "en", ("task_id", "planned_start_date"),
    ),
    "task.start_check": TemplateSpec(
        # Plan Phase 6 (second half): emitted by
        # `DailyTaskPromptsService.emit_start_checks` on `planned_start_date`
        # itself for a task still not started.
        "task_start_check", "en", ("task_id", "planned_start_date"),
    ),
    "task.midday_check": TemplateSpec(
        # Plan Phase 6 (second half): emitted by
        # `DailyTaskPromptsService.emit_midday_checks` for every
        # `in_progress` task.
        "task_midday_check", "en", ("task_id", "lifecycle_status"),
    ),
    "task.eod_check": TemplateSpec(
        # Plan Phase 6 (second half): emitted by
        # `DailyTaskPromptsService.emit_eod_checks` for every `in_progress`
        # task.
        "task_eod_check", "en", ("task_id", "lifecycle_status"),
    ),
    "task.prestart_warning": TemplateSpec(
        # `TaskReminderService`, 09:00 IST the day before
        # `planned_start_date` for a task not started yet.
        "task_prestart_warning", "en", ("task_id", "planned_start_date"),
    ),
    "task.sla_overdue": TemplateSpec(
        # 06:30 IST (EOD + 12h) the day after `planned_end_date`
        # for work still not submitted.
        "task_sla_overdue", "en", ("task_label", "project_name", "planned_end_date_label"),
    ),
    "task.sla_escalated": TemplateSpec(
        # 09:30 IST (EOD + 15h), same condition, to the PM (Admins: 5 PM digest).
        "task_sla_escalated", "en", ("task_id", "planned_end_date"),
    ),
    # ---- project events -------------------------------------------------
    "project.role_change_requested": TemplateSpec(
        "project_role_change_requested", "en", ("project_id", "role_type", "reason_code"),
    ),
    "project.role_change_approved": TemplateSpec(
        "project_role_change_approved", "en", ("project_id", "role_type"),
    ),
    "project.role_change_rejected": TemplateSpec(
        "project_role_change_rejected", "en", ("project_id", "role_type", "reason"),
    ),
    # ---- project_external_approval (gate) events -------------------------
    "project_external_approval.assigned": TemplateSpec(
        # WhatsApp gate workflow plan (U14): widened with gate_name/
        # project_name/due_date - U4 already writes these three keys into
        # this event's payload (project_gate_assignment.py), but without
        # this widening render_components only emitted the original two
        # parameters and the new fields never reached a rendered message.
        "external_approval_assigned", "en",
        ("gate_name", "project_name", "due_date_label", "approval_ref"),
    ),
    "project_external_approval.reassigned": TemplateSpec(
        # Same widening as .assigned above, same reason.
        "external_approval_reassigned", "en",
        ("approval_id", "assigned_to_user_id", "gate_name", "project_name", "due_date"),
    ),
    "project_external_approval.unassigned": TemplateSpec(
        "external_approval_unassigned", "en", ("approval_id", "previous_assignee_id"),
    ),
    "project_external_approval.submitted": TemplateSpec(
        # Doc's "external approval status update" template - the closest
        # doc-named match for a submission notice.
        "external_approval_status_update", "en", ("approval_id", "submission_id"),
    ),
    "project_external_approval.decided": TemplateSpec(
        "external_approval_decided", "en", ("approval_id", "decision", "reason"),
    ),
    "project_external_approval.status_checked": TemplateSpec(
        # Non-doc event type (Phase 3 advisory overlay table, the gate
        # analog of task.blocker_created) - mapped to the nearest
        # doc-aligned name, flagged for later product review.
        "external_approval_status_checked", "en", ("approval_id", "health", "note"),
    ),
    "project_external_approval.followup_required": TemplateSpec(
        # Plan Phase 6: emitted by `EscalationService.sweep_approval_followups`
        # for an `assigned` (not yet submitted) approval at or past `due_at`.
        "external_approval_followup_required", "en", ("approval_id", "assigned_to_user_id", "due_at"),
    ),
    "project_external_approval.escalated_to_admin": TemplateSpec(
        # Plan Phase 6: emitted by
        # `EscalationService.sweep_approval_escalations` once a
        # `followup`-stage tracking row has stayed open >= 6h and the
        # approval is still `assigned` on live re-check. Goes to the
        # assignee; Admins see it in the 5 PM urgent digest instead.
        "external_approval_escalated_to_admin", "en", ("approval_id", "assigned_to_user_id", "due_at"),
    ),
    "project_external_approval.due_reminder": TemplateSpec(
        # Plan Phase 6: registered ahead of emission, per Phase 1's registry
        # being meant to be complete/ahead of emission - the day-before
        # due-date reminder this maps to is emitted by a later dispatch's
        # `gate_reminder_scheduler.py`, not by anything in this dispatch.
        "external_approval_due_reminder", "en", ("approval_id", "assigned_to_user_id", "due_at"),
    ),
    # ---- WhatsApp gate workflow plan events (U14) -------------------------
    # Every entry below is a TBD_ placeholder (KTD14) - no literal template
    # body copy exists anywhere in this codebase; see the module-level note
    # above DEFAULT_TEMPLATE.
    # The 5 PM urgent digest for Admins/Super Admins
    # (app.services.admin_daily_digest; WHATSAPP_TEMPLATES.md #14). The button
    # opens the project in SiteOps.
    "admin.daily_urgent_digest": TemplateSpec(
        "siteops_admin_daily_urgent", "en",
        ("project_name", "digest_date", "delayed_tasks", "most_delayed",
         "delays_reported_today", "overdue_approvals", "escalations"),
        url_button_field="project_code",
    ),
    "project.activated": TemplateSpec(
        "TBD_project_activated", "en", ("project_id", "project_name"),
    ),
    "project.member_added": TemplateSpec(
        "TBD_project_member_added", "en", ("project_id", "employee_id", "project_role"),
    ),
    "project.vendor_mapped": TemplateSpec(
        # KTD19: a distinct event type from project.member_added, not the
        # same type reused with different payload keys - the two shapes
        # never overlap (person vs. vendor), so each gets its own entry.
        "TBD_project_vendor_mapped", "en", ("project_id", "vendor_id"),
    ),
    "project.vendor_removed": TemplateSpec(
        "TBD_project_vendor_removed", "en", ("project_id", "vendor_id", "reason"),
    ),
    "project_external_approval.accepted": TemplateSpec(
        # U5: the assignee's WhatsApp acknowledgement - distinct from the
        # U15 gate_confirmation.* entries below, which confirm back to
        # whoever sent a gate command, not this Admin-facing overlay event.
        "TBD_project_external_approval_accepted", "en",
        ("approval_id", "project_id", "response", "note"),
    ),
    "project_external_approval.declined": TemplateSpec(
        "TBD_project_external_approval_declined", "en",
        ("approval_id", "project_id", "response", "note"),
    ),
    # Snag list: the person a snag is tagged to. Only emitted when
    # settings.snag_whatsapp_enabled is on (after Meta approves the template
    # in WHATSAPP_TEMPLATES.md, #9).
    "snag.assigned": TemplateSpec(
        "snag_assigned", "en", ("tagged_by", "snag_title", "project_name", "area"),
    ),
    # Targets: the task's Supervisor and support staff when a target is set.
    # Only emitted when settings.target_whatsapp_enabled is on (after Meta
    # approves WHATSAPP_TEMPLATES.md #10).
    "target.set": TemplateSpec(
        "target_set", "en", ("set_by", "task_label", "project_name", "target_date"),
    ),
    # Welcome messages (app.services.welcome_messages; WHATSAPP_TEMPLATES.md
    # #11-#13). PM/Supervisor get the set-password button, its token minted
    # at send time (app.services.account_setup), never stored in the payload.
    "user.created": TemplateSpec(
        "siteops_welcome_staff", "en", ("name", "role_label", "email"),
    ),
    "user.created_with_login": TemplateSpec(
        "siteops_welcome_login", "en", ("name", "role_label", "email"),
        url_button_field="setup_token",
    ),
    "vendor_contact.created": TemplateSpec(
        "siteops_welcome_vendor", "en", ("contact_name", "vendor_name"),
    ),
    "user.offboarded": TemplateSpec(
        "TBD_user_offboarded", "en", ("user_id", "name"),
    ),
    # ---- gate command WhatsApp confirmations (U15) -------------------------
    # Sender-facing confirmations for the six gate commands
    # (GATEACCEPT/DECLINE/STATUS/OPEN/CLOSE/DECIDE) - distinct from the
    # project_external_approval.accepted/.declined above.
    "gate_confirmation.accepted": TemplateSpec(
        "TBD_gate_confirmation_accepted", "en", ("actor_user_id", "gate_name", "project_name"),
    ),
    "gate_confirmation.declined": TemplateSpec(
        "TBD_gate_confirmation_declined", "en", ("actor_user_id", "gate_name", "project_name"),
    ),
    "gate_confirmation.status_recorded": TemplateSpec(
        "TBD_gate_confirmation_status_recorded", "en",
        ("actor_user_id", "gate_name", "project_name", "health"),
    ),
    "gate_confirmation.session_opened": TemplateSpec(
        "TBD_gate_confirmation_session_opened", "en", ("actor_user_id", "gate_name", "project_name"),
    ),
    "gate_confirmation.session_closed": TemplateSpec(
        "TBD_gate_confirmation_session_closed", "en", ("actor_user_id", "gate_name", "project_name"),
    ),
    "gate_confirmation.session_cancelled": TemplateSpec(
        "TBD_gate_confirmation_session_cancelled", "en", ("actor_user_id", "gate_name", "project_name"),
    ),
    "gate_confirmation.decided": TemplateSpec(
        "TBD_gate_confirmation_decided", "en",
        ("actor_user_id", "gate_name", "project_name", "decision"),
    ),
    # ---- replies to a vendor's WhatsApp answer to a job -------------------
    # Free-form session text (see `TemplateSpec.session_text`): the vendor
    # has just messaged us, so no template is needed. Sent back to the
    # vendor contact who replied (`InboundMessageService._handle_vendor_contact`).
    **{
        f"vendor_reply.{kind}": TemplateSpec(f"session_vendor_reply_{kind}", "en", (), session_text=text)
        for kind, text in {
            "accepted": (
                "Thank you. You have accepted the job {task_label} on project {project_name}. "
                "The site team has been told."
            ),
            "declined": (
                "You have declined the job {task_label} on project {project_name}. "
                "The site team has been told and will contact you if needed."
            ),
            "question_sent": (
                "Your question about the job {task_label} on project {project_name} has been sent "
                "to the site team. They will get back to you."
            ),
            "already_answered": (
                "You have already answered for the job {task_label} on project {project_name}. "
                "Please call the site team if you need to change your answer."
            ),
            "no_longer_assigned": (
                "The job {task_label} on project {project_name} is no longer assigned to you, "
                "so your answer was not recorded."
            ),
            "code_not_found": (
                "Sorry, the job code {ref} does not match any open job for your company. "
                "Please check the code in the job message and try again."
            ),
            "not_recorded": (
                "Sorry, we could not record your answer right now. Please call the site team."
            ),
            # Material orders (ORDERACCEPT / ORDERDECLINE <MO number>).
            "order_accepted": (
                "Thank you. You have accepted material order {order_ref} for project {project_name}, "
                "to deliver on {delivery_date_label}. The site team has been told."
            ),
            "order_declined": (
                "You have declined material order {order_ref} for project {project_name}. "
                "The site team has been told and will contact you if needed."
            ),
            "order_already_answered": (
                "Material order {order_ref} for project {project_name} is already {order_status_label}, "
                "so your answer was not recorded. Please call the site team if something has changed."
            ),
            "order_delivery_confirmed": (
                "Thank you. The site team knows you will deliver material order {order_ref} "
                "for project {project_name} on {delivery_date_label}."
            ),
            "order_delivery_delayed": (
                "Thank you for telling us. The site team has been told that material order {order_ref} "
                "for project {project_name} can't arrive on {delivery_date_label}. They will call you."
            ),
            "order_not_found": (
                "Sorry, the order number {ref} does not match any order for your company. "
                "Please check the number in the order message and try again."
            ),
            "not_understood": (
                "Sorry, we could not understand this message. To answer a job or a material order, "
                "tap Accept or Decline on its message. You can also reply ACCEPT or DECLINE followed by "
                "the job code (for example: ACCEPT 1A2B3C4D), or ORDERACCEPT or ORDERDECLINE followed by "
                "the order number (for example: ORDERACCEPT MO1042)"
            ),
        }.items()
    },
    # ---- report events ---------------------------------------------------
    "report.weekly_summary_generated": TemplateSpec(
        # Plan Phase 8: emitted by `weekly_summary_scheduler.py` after
        # `ReportGenerationService.generate` produces a new weekly
        # `ReportSnapshot` on its 7-day cadence. No doc template names a
        # "weekly summary ready" notice specifically - the closest
        # doc-aligned name is used, flagged for later product review per
        # the plan's Decisions section. `aggregate_type="project"` routes
        # this through `_resolve_pm_supervisor_recipients` unchanged (Admins
        # get only the 5 PM urgent digest).
        "weekly_project_summary", "en", ("project_id", "report_snapshot_id"),
    ),
    # ---- broadcast events (Milestone 1 Phase 2) --------------------------
    "broadcast.message_dispatched": TemplateSpec(
        "project_broadcast_announcement", "en", ("project_name", "title", "message_body"),
    ),
}


# ---- v2 templates (tools/siteops_templates_v2.py) --------------------------
# Used instead of TEMPLATE_REGISTRY when `settings.whatsapp_templates_v2` is
# on. Every v2 template has the "Project: {{1}}" header, and the staff ones an
# "Open in SiteOps" button whose `{{1}}` is the project code. The exact Meta
# text and button order live in `tools/siteops_templates_v2.py`, and
# `tests/test_whatsapp_templates_v2.py` keeps the two in step.


def _v2(name: str, *fields: str, link: bool = True, quick_replies: tuple[str, ...] = ()) -> TemplateSpec:
    return TemplateSpec(
        name, "en", fields, header_field="project_name",
        url_button_field="project_code" if link else None, quick_reply_payloads=quick_replies,
    )


def _v2_text(name: str, text: str) -> TemplateSpec:
    return TemplateSpec(name, "en", (), session_text=text)


_TASK_ESCALATION = _v2("task_escalation", "task_label", "escalation_issue", "assignee_names")
_REVIEW_RESULT = _v2("task_review_result", "review_result_label", "task_label", "reviewer_label", "remarks")
_APPROVAL_ASSIGNED = _v2(
    "approval_assigned", "gate_name", "approval_due_label", "assigned_by_name",
    quick_replies=("GATEACCEPT {approval_ref}", "GATEDECLINE {approval_ref}"),
)
_APPROVAL_HANDED_OVER = _v2("approval_handed_over", "gate_name", "approval_assignee_name", link=False)
_APPROVAL_UPDATE = _v2("approval_status_notice", "approval_outcome", "gate_name", "approval_actor_name", "approval_note")
_APPROVAL_REMINDER = _v2(
    "approval_reminder", "approval_reminder_stage", "gate_name", "approval_due_label", "approval_assignee_name",
)
_PROJECT_ADDED = _v2("project_added", "recipient_role_label", "site_address", "pm_contact")
_VENDOR_ADDED = _v2("vendor_added_to_project", "recipient_vendor_name", "site_address", "pm_contact", link=False)
_ROLE_CHANGE = _v2("role_change_update", "role_change_outcome", "role_label", "role_change_person", "role_change_reason")

# Material orders: the vendor gets the order (Accept / Decline send
# ORDERACCEPT / ORDERDECLINE <MO number>) and a cancellation; the project's PM
# and Supervisor get the vendor's answer. Only emitted while
# settings.material_order_whatsapp_enabled is on.
# Vendor messages that list the items: one template per item count (a
# template field can't hold line breaks, so each item is its own "•" line),
# and a _list variant for 6+ items with the full list as a PDF header.
# `materials._emit` sets `item_variant` ("1".."5" or "list") and item_1..;
# `pick_item_variant` swaps in the right one at send time.
MAX_ITEM_LINES = 5


def _item_family(name: str, head: tuple[str, ...], quick_replies: tuple[str, ...]) -> dict[str, TemplateSpec]:
    family = {
        str(count): _v2(f"{name}_{count}", *head, *(f"item_{i}" for i in range(1, count + 1)), link=False, quick_replies=quick_replies)
        for count in range(1, MAX_ITEM_LINES + 1)
    }
    family["list"] = TemplateSpec(
        f"{name}_list", "en",
        ("project_name", *head, "item_count", "item_1", "item_2", "item_3", "item_4", "items_more"),
        quick_reply_payloads=quick_replies, header_document=True,
    )
    return family


ITEM_VARIANTS: dict[str, dict[str, TemplateSpec]] = {
    "material_order.placed": _item_family(
        "material_order_new", ("order_label", "delivery_date_label", "site_address", "site_contact", "order_notes"),
        ("ORDERACCEPT {order_ref}", "ORDERDECLINE {order_ref}"),
    ),
    "material_order.delivery_reminder": _item_family(
        "material_delivery_tomorrow", ("order_label", "delivery_date_label", "site_address", "site_contact"),
        ("ORDERCONFIRM {order_ref}", "ORDERDELAY {order_ref}"),
    ),
}


def pick_item_variant(event_type: str, spec: TemplateSpec | None, payload: dict) -> TemplateSpec | None:
    """The variant for this message's item count. An event queued without
    `item_variant` (older code) gets the one-item variant, its items on one line."""
    family = ITEM_VARIANTS.get(event_type)
    if spec is None or family is None or spec not in family.values():
        return spec
    return family.get(str(payload.get("item_variant") or "1"), spec)


_MATERIAL_ORDER_NEW = ITEM_VARIANTS["material_order.placed"]["1"]
_MATERIAL_ORDER_CANCELLED = _v2(
    "material_order_cancelled", "order_label", "delivery_date_label", "reason", "site_contact", link=False,
)
_MATERIAL_ORDER_RESPONSE = _v2("material_order_response", "order_label", "vendor_label", "response_label", "note")
# Reminders around an order (sent by the material reminder scheduler).
_MATERIAL_DRAFT_REMINDER = _v2(
    "material_draft_reminder", "order_label", "task_label", "task_start_label", "vendor_label", "item_count",
    "items_label", "lead_days",
)
_MATERIAL_DELIVERY_TOMORROW = ITEM_VARIANTS["material_order.delivery_reminder"]["1"]
# The answer to a vendor's tap on an order (Accept / Decline / Will deliver /
# Can't deliver): templates, so they look like the order itself.
_MATERIAL_REPLIES = {
    "vendor_reply.order_accepted": _v2(
        "material_order_accepted_reply", "order_ref", "delivery_date_label", "site_address", "site_contact", link=False),
    "vendor_reply.order_declined": _v2(
        "material_order_declined_reply", "order_ref", "delivery_date_label", "site_contact", link=False),
    "vendor_reply.order_delivery_confirmed": _v2(
        "material_delivery_confirmed_reply", "order_ref", "delivery_date_label", "site_address", "site_contact", link=False),
    "vendor_reply.order_delivery_delayed": _v2(
        "material_delivery_delayed_reply", "order_ref", "delivery_date_label", "site_contact", link=False),
}
_MATERIAL_ORDER_CHANGED = _v2(
    "material_order_changed", "order_label", "change_label", "before_label", "after_label", "site_contact",
    link=False, quick_replies=("ORDERACCEPT {order_ref}", "ORDERDECLINE {order_ref}"),
)
_MATERIAL_TASK_MOVED = _v2(
    "material_task_moved", "order_label", "vendor_label", "task_label", "task_start_label", "delivery_date_label",
)
_MATERIAL_DELIVERY_CHECK = _v2(
    "material_delivery_check", "order_label", "vendor_label", "delivery_date_label", "item_count", "items_label",
)
# Created only in the v2 design, so they send the same with v2 on or off.
TEMPLATE_REGISTRY.update({
    "material_order.placed": _MATERIAL_ORDER_NEW,
    "material_order.cancelled": _MATERIAL_ORDER_CANCELLED,
    "material_order.vendor_responded": _MATERIAL_ORDER_RESPONSE,
    "material_order.draft_due": _MATERIAL_DRAFT_REMINDER,
    "material_order.delivery_reminder": _MATERIAL_DELIVERY_TOMORROW,
    "material_order.changed": _MATERIAL_ORDER_CHANGED,
    "material_order.task_moved": _MATERIAL_TASK_MOVED,
    "material_order.delivery_overdue": _MATERIAL_DELIVERY_CHECK,
    **_MATERIAL_REPLIES,
})

V2_TEMPLATES: dict[str, TemplateSpec] = {
    # ---- tasks ---------------------------------------------------------
    "task.status_changed": _v2(
        "task_status_changed", "task_label", "before_status_label", "target_status_label", "actor_name", "reason",
    ),
    "task.verification_recorded": _REVIEW_RESULT,
    "task.approval_recorded": _REVIEW_RESULT,
    "task.blocker_created": _v2("task_blocker_raised", "task_label", "type_label", "description", "reporter_name"),
    "task.blocker_resolved": _v2("task_blocker_cleared", "task_label", "blocker_type_label", "resolver_name"),
    "task.delay_recorded": _v2(
        "task_delay_added", "task_label", "impact_days", "responsibility_type_label", "delay_reason",
    ),
    "task.support_assigned": _v2("task_support_added", "task_label", "employee_name", "responsibility_label"),
    "task.support_ended": _v2(
        "task_support_changed", "task_label", "previous_employee_name", "replacement_employee_name", "reason_code_label",
    ),
    "task.evidence_submitted": _v2("task_work_submitted", "task_label", "submitter_name", "update_type_label"),
    "task.vendor_responded": _v2("assignment_response_notice", "response_label", "task_label", "vendor_label", "note"),
    "task.added": _v2(
        "task_added", "task_label", "planned_start_date_label", "planned_end_date_label", "added_by_name", "reason",
    ),
    "task.rescheduled": _v2("task_dates_changed", "task_label", "old_dates_label", "new_dates_label", "reason"),
    "task.prestart_warning": _v2("task_starts_tomorrow", "task_label", "task_start_label"),
    "task.start_check": _v2("task_starts_today", "task_label", "assignee_names"),
    "task.eod_check": _v2("task_daily_update", "task_label", "task_status_label"),
    "task.eod_followup_required": _v2("task_no_update", "task_label", "last_update_label", "update_sla_hours"),
    "task.sla_overdue": _v2("task_overdue", "task_label", "task_end_label", "task_status_label"),
    "task.sla_escalated": _TASK_ESCALATION,
    "task.escalated_to_admin": _TASK_ESCALATION,
    # Vendor-only events: staff get nothing (see V2_AUDIENCE_TEMPLATES).
    "task.vendor_assigned": _v2(
        "task_assigned_vendor", "task_label", "task_start_label", "task_end_label", "site_contact",
        link=False, quick_replies=("ACCEPT {assignment_ref}", "DECLINE {assignment_ref}"),
    ),
    "task.vendor_unassigned": _v2("task_vendor_removed", "task_label", "reason", link=False),
    # ---- material orders (app/services/materials.py) ---------------------
    "material_order.placed": _MATERIAL_ORDER_NEW,
    "material_order.cancelled": _MATERIAL_ORDER_CANCELLED,
    "material_order.vendor_responded": _MATERIAL_ORDER_RESPONSE,
    "material_order.draft_due": _MATERIAL_DRAFT_REMINDER,
    "material_order.delivery_reminder": _MATERIAL_DELIVERY_TOMORROW,
    "material_order.changed": _MATERIAL_ORDER_CHANGED,
    "material_order.task_moved": _MATERIAL_TASK_MOVED,
    "material_order.delivery_overdue": _MATERIAL_DELIVERY_CHECK,
    **_MATERIAL_REPLIES,
    # ---- external approvals -------------------------------------------
    "project_external_approval.assigned": _APPROVAL_ASSIGNED,
    "project_external_approval.reassigned": _APPROVAL_ASSIGNED,
    "project_external_approval.unassigned": _APPROVAL_HANDED_OVER,
    "project_external_approval.submitted": _APPROVAL_UPDATE,
    "project_external_approval.decided": _APPROVAL_UPDATE,
    "project_external_approval.due_reminder": _APPROVAL_REMINDER,
    "project_external_approval.followup_required": _APPROVAL_REMINDER,
    "project_external_approval.escalated_to_admin": _APPROVAL_REMINDER,
    # ---- project and people --------------------------------------------
    "project.activated": _PROJECT_ADDED,
    "project.member_added": _PROJECT_ADDED,
    "project.vendor_mapped": _VENDOR_ADDED,
    "project.vendor_removed": _v2("project_vendor_removed", "vendor_company", "reason", link=False),
    "project.role_change_requested": _ROLE_CHANGE,
    "project.role_change_approved": _ROLE_CHANGE,
    "project.role_change_rejected": _ROLE_CHANGE,
    "report.weekly_summary_generated": _v2(
        "weekly_project_summary", "week_label", "tasks_done", "tasks_in_progress", "tasks_overdue", "open_blockers",
    ),
    "broadcast.message_dispatched": _v2("project_broadcast", "title", "message_body", "sender_name", link=False),
    # ---- replies to an employee's own WhatsApp gate command (session text)
    "gate_confirmation.accepted": _v2_text(
        "session_gate_accepted",
        "You have accepted the approval {gate_name} on project {project_name}. Thank you.",
    ),
    "gate_confirmation.declined": _v2_text(
        "session_gate_declined",
        "You have declined the approval {gate_name} on project {project_name}. The admin has been told.",
    ),
    "gate_confirmation.status_recorded": _v2_text(
        "session_gate_status_recorded",
        "Status recorded for the approval {gate_name} on project {project_name}: {health_label}.",
    ),
    "gate_confirmation.session_opened": _v2_text(
        "session_gate_upload_opened",
        "Upload opened for the approval {gate_name} on project {project_name}. Send the photos or documents now, "
        "then reply GATECLOSE to submit them, or GATECANCEL to stop without submitting.",
    ),
    "gate_confirmation.session_closed": _v2_text(
        "session_gate_upload_submitted",
        "Your documents for the approval {gate_name} on project {project_name} have been submitted for review.",
    ),
    "gate_confirmation.session_cancelled": _v2_text(
        "session_gate_upload_cancelled",
        "The upload for the approval {gate_name} on project {project_name} was cancelled. Nothing was submitted.",
    ),
    "gate_confirmation.decided": _v2_text(
        "session_gate_decided",
        "Your decision ({decision_label}) on the approval {gate_name} for project {project_name} has been recorded.",
    ),
}

# Per-recipient overrides: event type -> {audience: spec, or None to send that
# audience nothing}. Audiences (`MessageDispatchService._audience`):
# "vendor" (a vendor contact), "assignee" / "previous_assignee" (an
# external approval's current / previous assignee), "self" (the employee
# the event is about), "staff" (everyone else).
V2_AUDIENCE_TEMPLATES: dict[str, dict[str, TemplateSpec | None]] = {
    "task.vendor_assigned": {"staff": None},
    "task.vendor_unassigned": {"staff": None},
    "material_order.placed": {"staff": None},
    "material_order.cancelled": {"staff": None},
    "material_order.vendor_responded": {"vendor": None},
    "material_order.draft_due": {"vendor": None},
    "material_order.delivery_reminder": {"staff": None},
    "material_order.changed": {"staff": None},
    "material_order.task_moved": {"vendor": None},
    "material_order.delivery_overdue": {"vendor": None},
    "task.rescheduled": {"vendor": _v2(
        "vendor_task_dates_changed", "task_label", "old_dates_label", "new_dates_label", "reason", "site_contact",
        link=False,
    )},
    "task.prestart_warning": {"vendor": _v2(
        "vendor_task_starts_tomorrow", "task_label", "task_start_label", "site_address", "site_contact", link=False,
    )},
    "project.activated": {"vendor": _VENDOR_ADDED},
    "project.member_added": {"staff": None},
    "project.vendor_mapped": {"staff": None},
    # Admin is copied on every approval event; these are only for the people
    # they are about.
    "project_external_approval.assigned": {"staff": None, "previous_assignee": None},
    "project_external_approval.reassigned": {"staff": None, "previous_assignee": _APPROVAL_HANDED_OVER},
    "project_external_approval.unassigned": {"staff": None, "assignee": None},
    "project_external_approval.submitted": {"assignee": None},
    "project_external_approval.due_reminder": {"staff": None},
    "project_external_approval.followup_required": {"staff": None},
}

# Events that send nothing on WhatsApp in v2: merged into another reminder
# (readiness check -> pre-start warning), dropped as too frequent (midday
# check), or kept in-app only.
V2_SILENT_EVENTS = frozenset({
    "task.readiness_check",
    "task.midday_check",
    "task.readiness_declared",
    "task.completion_followup_required",
    "project_external_approval.status_checked",
    "project_external_approval.accepted",
    "project_external_approval.declined",
    "user.offboarded",
})


def resolve_for(event_type: str, audience: str = "staff") -> TemplateSpec | None:
    """The template one recipient gets for `event_type`, or None for "send
    them nothing". Without `settings.whatsapp_templates_v2` this is the v1
    registry, the same for everyone. With it, the v2 template (or its
    per-audience override); event types v2 doesn't cover (welcome
    messages, snags, targets, vendor replies) keep their v1 entry."""
    from app.config import settings

    if not settings.whatsapp_templates_v2:
        return resolve(event_type)
    if event_type in V2_SILENT_EVENTS:
        return None
    overrides = V2_AUDIENCE_TEMPLATES.get(event_type, {})
    if audience in overrides:
        return overrides[audience]
    return V2_TEMPLATES.get(event_type) or resolve(event_type)


def resolve(event_type: str) -> TemplateSpec:
    """Registry lookup with a logged, non-raising fallback. Never returns a
    `TemplateSpec` built from the raw `event_type` string itself - an
    unmapped event type degrades to `DEFAULT_TEMPLATE`, not a fabricated
    template name derived from internal wording."""
    spec = TEMPLATE_REGISTRY.get(event_type)
    if spec is not None:
        return spec
    logger.warning("No template registered for event_type=%r; falling back to default template.", event_type)
    return DEFAULT_TEMPLATE


def render_components(spec: TemplateSpec, payload: dict) -> list[dict]:
    """Builds Meta's WhatsApp template body-parameters shape (the
    `components` list `MetaCloudApiAdapter._build_body` already reads off
    `payload["components"]`, but nothing has ever populated until now).

    A spec with no `variable_order` (e.g. `DEFAULT_TEMPLATE`) gets no body
    component - Meta rejects a body component with an empty `parameters`
    list for a template that has no placeholders. A spec with a
    `url_button_field` also gets a URL-button component for button 0.

    Meta also rejects an empty-string parameter, so an optional field that
    is missing or blank (a `reason` on a normal status change, `remarks` on
    an approval) is sent as `EMPTY_PARAMETER_TEXT` instead, and a parameter
    may not contain new lines, tabs or more than four spaces in a row
    (error 132018), so those are collapsed to single spaces."""
    components: list[dict] = []
    if spec.header_document:
        components.append({
            "type": "header",
            "parameters": [{"type": "document", "document": {
                "link": payload.get("items_pdf_link") or "",
                "filename": payload.get("items_pdf_filename") or "item-list.pdf",
            }}],
        })
    if spec.header_field:
        components.append({
            "type": "header",
            "parameters": [{"type": "text", "text": _header_text(payload.get(spec.header_field))}],
        })
    if spec.variable_order:
        components.append({
            "type": "body",
            "parameters": [{"type": "text", "text": _parameter_text(payload.get(key))} for key in spec.variable_order],
        })
    for index, payload_format in enumerate(spec.quick_reply_payloads):
        components.append({
            "type": "button",
            "sub_type": "quick_reply",
            "index": str(index),
            "parameters": [{"type": "payload", "payload": _format_fields(payload_format, payload)}],
        })
    if spec.url_button_field:
        components.append({
            "type": "button",
            "sub_type": "url",
            "index": str(len(spec.quick_reply_payloads)),
            "parameters": [{"type": "text", "text": _parameter_text(payload.get(spec.url_button_field))}],
        })
    return components


def render_session_text(spec: TemplateSpec, payload: dict) -> str:
    """The free-form text of a `session_text` spec, filled from `payload`.
    A missing field shows as `EMPTY_PARAMETER_TEXT`, never raises."""
    return _format_fields(spec.session_text or "", payload)


class _FieldsOrDash(dict):
    def __missing__(self, key: str) -> str:
        return EMPTY_PARAMETER_TEXT


def _format_fields(text: str, payload: dict) -> str:
    return text.format_map(_FieldsOrDash({key: _parameter_text(value) for key, value in payload.items()}))


EMPTY_PARAMETER_TEXT = "-"
# A text header is at most 60 characters including its fixed text
# ("Project: " in the v2 templates), so the value is cut to fit.
HEADER_VALUE_MAX = 60 - len("Project: ")


def _header_text(value: object) -> str:
    text = _parameter_text(value)
    return text if len(text) <= HEADER_VALUE_MAX else text[: HEADER_VALUE_MAX - 1].rstrip() + "…"


def _parameter_text(value: object) -> str:
    text = "" if value is None else " ".join(str(value).split())
    return text or EMPTY_PARAMETER_TEXT


def audit_template_registry() -> list[dict]:
    """Returns a structured audit inventory of every entry in
    `TEMPLATE_REGISTRY`, categorizing each template as `'configured'` or
    `'placeholder_tbd'`."""
    inventory: list[dict] = []
    for event_type, spec in TEMPLATE_REGISTRY.items():
        inventory.append({
            "event_type": event_type,
            "meta_template_name": spec.meta_template_name,
            "language": spec.language,
            "variable_order": spec.variable_order,
            "status": "placeholder_tbd" if spec.is_placeholder else "configured",
        })
    return inventory
