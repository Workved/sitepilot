"""SiteOps WhatsApp templates, v2 design: creates them in Meta for review.

Every template has the same shape:

    Header   Project: {{1}}            (the project name, bold in WhatsApp)
    Body     *<emoji> <title>*          (what happened)
             Label: {{1}} ...           (2-5 facts, task first)
             <one action sentence>
    Footer   Workved SiteOps
    Buttons  Accept / Decline (quick replies, when an answer is needed)
             Open in SiteOps (staff only - vendors have no portal access)

Header and body variables are numbered separately, as Meta requires. The
quick-reply buttons carry a payload set at send time (e.g. "ACCEPT 1a2b3c4d")
that the webhook reads back as a typed command. The URL button opens the
project in the web app; its `{{1}}` is the project code.

Standard library only. Reads WHATSAPP_ACCESS_TOKEN (and optionally
WHATSAPP_API_VERSION) from the environment or the repo-root .env.

    python3 tools/siteops_templates_v2.py --dry-run
    python3 tools/siteops_templates_v2.py --waba-id 350871471452682
    python3 tools/siteops_templates_v2.py --waba-id 350871471452682 --only task_overdue
    python3 tools/siteops_templates_v2.py --waba-id 350871471452682 --status

The python.org Python on macOS has no CA bundle; set SSL_CERT_FILE to
certifi's (`python3 -m certifi`) if requests fail with a certificate error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

LANGUAGE = "en"
CATEGORY = "UTILITY"
FOOTER = "Workved SiteOps"
HEADER = "Project: {{1}}"
HEADER_SAMPLE = "Futurex Office"
OPEN_BUTTON = "Open in SiteOps"

APP = "https://sitepilot-brown.vercel.app/"
SAMPLE_PROJECT_CODE = "PRJ-20260803-138101"
LINKS = {
    "task": APP + "?tab=execution&project={{1}}",
    "approval": APP + "?tab=execution&pane=approvals&project={{1}}",
    "project": APP + "?tab=projects&project={{1}}",
    "materials": APP + "?tab=materials&project={{1}}",
}


@dataclass(frozen=True)
class Template:
    name: str
    audience: str
    trigger: str
    title: str
    body: str
    samples: tuple[str, ...]
    fields: tuple[str, ...]
    link: str | None = None  # key of LINKS, or None for no Open button
    quick_replies: tuple[str, ...] = field(default=())
    # A PDF as the header instead of "Project: {{1}}" (the full item list of
    # a long material order); the project name then goes in the body.
    document_header: bool = False

    @property
    def body_text(self) -> str:
        return f"*{self.title}*\n\n{self.body}"


TEMPLATES: list[Template] = [
    # ---- vendors: never an Open button (no portal access) -----------------
    Template(
        "vendor_added_to_project", "Vendor primary contact", "project.activated / project.vendor_mapped",
        "🤝 Your company is on this project",
        "Company: {{1}}\nSite: {{2}}\nProject manager: {{3}}\n\n"
        "We will send your work and start dates here on WhatsApp.",
        ("Sharma Tiles", "Sector 62, Noida", "Priya Mehta, +91 98110 55555"),
        ("Vendor company", "Site address", "PM name and phone"),
    ),
    Template(
        "task_assigned_vendor", "Vendor point person + primary contact", "task.vendor_assigned",
        "📋 New work for you",
        "Task: {{1}}\nStarts: {{2}}\nDue: {{3}}\nSite contact: {{4}}\n\n"
        "Please accept or decline this job.",
        ("T003 - Flooring", "08 Dec 2026", "15 Dec 2026", "Ravi Kumar, +91 98100 12345"),
        ("Task code and name", "Planned start", "Planned end", "Supervisor name and phone"),
        quick_replies=("Accept", "Decline"),
    ),
    Template(
        "vendor_task_starts_tomorrow", "Vendor point person + primary contact", "task.prestart_warning",
        "⏰ Your work starts tomorrow",
        "Task: {{1}}\nStart date: {{2}}\nSite: {{3}}\nSite contact: {{4}}\n\n"
        "Please arrive on time with your team and material. Call the site contact if anything is not ready.",
        ("T003 - Flooring", "08 Dec 2026", "Sector 62, Noida", "Ravi Kumar, +91 98100 12345"),
        ("Task code and name", "Planned start", "Site address", "Supervisor name and phone"),
    ),
    Template(
        "vendor_task_dates_changed", "Vendor point person + primary contact", "task.rescheduled",
        "📅 Your work dates changed",
        "Task: {{1}}\nOld dates: {{2}}\nNew dates: {{3}}\nReason: {{4}}\nSite contact: {{5}}\n\n"
        "Please plan your team and material for the new dates.",
        ("T003 - Flooring", "08-15 Dec", "11-18 Dec", "Tiles delivery moved", "Ravi Kumar, +91 98100 12345"),
        ("Task code and name", "Old start-end", "New start-end", "Reason", "Supervisor name and phone"),
    ),
    Template(
        "task_vendor_removed", "Vendor", "task.vendor_unassigned",
        "❎ Task no longer assigned to you",
        "Task: {{1}}\nReason: {{2}}\n\n"
        "You don't need to work on this task any more. Please contact the site supervisor if you have questions.",
        ("T003 - Flooring", "Scope moved to another vendor"),
        ("Task code and name", "Reason"),
    ),
    Template(
        "project_vendor_removed", "Vendor", "project.vendor_removed",
        "❎ Removed from project",
        "Company: {{1}}\nReason: {{2}}\n\n"
        "Your company is no longer working on this project. Please contact the project manager if you have questions.",
        ("Sharma Tiles", "Work completed"),
        ("Vendor company", "Reason"),
    ),
    # ---- work assigned or changed (staff) ---------------------------------
    Template(
        "task_support_added", "Added employee, PM, Supervisor", "task.support_assigned",
        "🤝 Added to a task",
        "Task: {{1}}\nPerson: {{2}}\nRole on task: {{3}}\n\nOpen the task to see the plan and dates.",
        ("T003 - Flooring", "Amit Sharma", "Site support"),
        ("Task code and name", "Employee name", "Responsibility"),
        link="task",
    ),
    Template(
        "task_support_changed", "Previous + new employee, PM, Supervisor", "task.support_ended",
        "🔁 Task team changed",
        "Task: {{1}}\nRemoved: {{2}}\nReplaced by: {{3}}\nReason: {{4}}\n\n"
        "Open the task to see who is working on it now.",
        ("T003 - Flooring", "Amit Sharma", "Neha Singh", "Moved to another site"),
        ("Task code and name", "Previous employee", "Replacement (or -)", "Reason"),
        link="task",
    ),
    Template(
        "task_added", "PM, Supervisor", "task.added",
        "➕ New task added",
        "Task: {{1}}\nPlanned: {{2}} to {{3}}\nAdded by: {{4}}\nReason: {{5}}\n\n"
        "Please check it fits the site plan.",
        ("T014 - False ceiling", "10 Dec 2026", "18 Dec 2026", "Priya Mehta", "Client added cabin ceiling"),
        ("Task code and name", "Planned start", "Planned end", "Added by", "Reason"),
        link="task",
    ),
    Template(
        "task_dates_changed", "PM, Supervisor, assignee", "task.rescheduled",
        "📅 Task dates changed",
        "Task: {{1}}\nOld dates: {{2}}\nNew dates: {{3}}\nReason: {{4}}\n\n"
        "Please plan your team and material for the new dates.",
        ("T003 - Flooring", "08-15 Dec", "11-18 Dec", "Tiles delivery moved"),
        ("Task code and name", "Old start-end", "New start-end", "Reason"),
        link="task",
    ),
    # ---- daily reminders ----------------------------------------------------
    Template(
        "task_starts_tomorrow", "Assignee, Supervisor", "task.prestart_warning + task.readiness_check",
        "⏰ Task starts tomorrow",
        "Task: {{1}}\nStart date: {{2}}\n\n"
        "Please make sure material, labour and site access are ready. If anything is missing, raise a blocker today.",
        ("T003 - Flooring", "08 Dec 2026"),
        ("Task code and name", "Planned start"),
        link="task",
    ),
    Template(
        "task_starts_today", "Assignee or Supervisor", "task.start_check",
        "🟢 Task starts today",
        "Task: {{1}}\nAssigned to: {{2}}\n\nPlease mark it In progress in SiteOps once work begins.",
        ("T003 - Flooring", "Ravi Kumar"),
        ("Task code and name", "Assignee"),
        link="task",
    ),
    Template(
        "task_daily_update", "Assignee", "task.eod_check",
        "📝 Today's update needed",
        "Task: {{1}}\nStatus: {{2}}\n\nPlease share today's progress and photos before you leave the site.",
        ("T003 - Flooring", "In progress"),
        ("Task code and name", "Current status"),
        link="task",
    ),
    Template(
        "task_no_update", "Assignee or Supervisor", "task.eod_followup_required",
        "🔔 No update received",
        "Task: {{1}}\nLast update: {{2}}\n\n"
        "There has been no update for more than {{3}} hours. Please post one now.",
        ("T003 - Flooring", "05 Dec, 6:40 PM", "24"),
        ("Task code and name", "Last activity time", "Update SLA in hours"),
        link="task",
    ),
    Template(
        "task_overdue", "Assignee (Supervisor if unassigned)", "task.sla_overdue",
        "⚠️ Task overdue",
        "Task: {{1}}\nWas due: {{2}}\nStatus: {{3}}\n\n"
        "Please finish and submit it today, or record a delay with the reason.",
        ("T003 - Flooring", "05 Dec 2026", "In progress"),
        ("Task code and name", "Planned end", "Current status"),
        link="task",
    ),
    Template(
        "task_escalation", "PM, Admin", "task.sla_escalated + task.escalated_to_admin",
        "🚨 Needs your attention",
        "Task: {{1}}\nIssue: {{2}}\nResponsible: {{3}}\n\n"
        "The earlier reminder got no response. Please follow up with the team.",
        ("T003 - Flooring", "Overdue since 05 Dec", "Ravi Kumar"),
        ("Task code and name", "Overdue since ... / No update for ... hours", "Assignee or vendor"),
        link="task",
    ),
    # ---- task progress ----------------------------------------------------
    Template(
        "task_status_changed", "PM, Supervisor, people on the task", "task.status_changed",
        "🔄 Status updated",
        "Task: {{1}}\nStatus: {{2}} → {{3}}\nUpdated by: {{4}}\nNote: {{5}}\n\nOpen the task for details.",
        ("T003 - Flooring", "Ready", "In progress", "Ravi Kumar", "Material delivered"),
        ("Task code and name", "Previous status", "New status", "Updated by", "Reason (or -)"),
        link="task",
    ),
    Template(
        "task_work_submitted", "PM, Supervisor", "task.evidence_submitted",
        "📸 Work submitted for review",
        "Task: {{1}}\nSubmitted by: {{2}}\nUpdate: {{3}}\n\nPlease review the photos and verify the work.",
        ("T003 - Flooring", "Ravi Kumar", "Completion photos"),
        ("Task code and name", "Submitted by", "Update type"),
        link="task",
    ),
    Template(
        "task_review_result", "People on the task, PM, Supervisor, Admin", "task.verification_recorded + task.approval_recorded",
        "🔍 Review result: {{1}}",
        "Task: {{2}}\nReviewed by: {{3}}\nRemarks: {{4}}\n\nOpen the task for the next step.",
        ("Approved", "T003 - Flooring", "Priya Mehta (PM)", "Finish quality is good"),
        ("Verified / Approved / Rework needed / Rejected", "Task code and name", "Reviewer and role", "Remarks (or -)"),
        link="task",
    ),
    Template(
        "task_blocker_raised", "PM, Supervisor", "task.blocker_created",
        "🚧 Blocker raised",
        "Task: {{1}}\nType: {{2}}\nDetails: {{3}}\nRaised by: {{4}}\n\nPlease check and help clear it.",
        ("T003 - Flooring", "Material shortage", "Tiles not delivered yet", "Ravi Kumar"),
        ("Task code and name", "Blocker type", "Description", "Raised by"),
        link="task",
    ),
    Template(
        "task_blocker_cleared", "PM, Supervisor, people on the task", "task.blocker_resolved",
        "✅ Blocker cleared",
        "Task: {{1}}\nBlocker: {{2}}\nCleared by: {{3}}\n\nWork on this task can continue.",
        ("T003 - Flooring", "Material shortage", "Priya Mehta"),
        ("Task code and name", "Blocker type", "Resolved by"),
        link="task",
    ),
    Template(
        "task_delay_added", "PM, Supervisor", "task.delay_recorded",
        "⏳ Delay recorded",
        "Task: {{1}}\nDelay: {{2}} day(s)\nResponsibility: {{3}}\nReason: {{4}}\n\n"
        "Please check the effect on the project schedule.",
        ("T003 - Flooring", "2", "Vendor", "Tiles delivery late"),
        ("Task code and name", "Days", "Responsibility", "Reason"),
        link="task",
    ),
    Template(
        # Was `assignment_response`, which Meta approved as MARKETING
        # (2026-12-07) - a title made only of a variable reads as promotional.
        # A fixed title and a sentence saying what the reply belongs to.
        "assignment_response_notice", "PM, Supervisor", "task.vendor_responded (+ approval accept/decline later)",
        "📬 Reply to a work assignment",
        "Reply: {{1}}\nWork: {{2}}\nFrom: {{3}}\nNote: {{4}}\n\n"
        "This reply was sent on WhatsApp to a work assignment in your project. "
        "Open SiteOps to see the assignment and plan the next step.",
        ("Job declined", "T003 - Flooring", "Sharma Tiles (Ravi Kumar)", "Team busy until 20 Dec"),
        ("Job accepted / Job declined / Question about the job", "Task or approval name", "Vendor or employee", "Their note (or -)"),
        link="task",
    ),
    # ---- external approvals ----------------------------------------------
    Template(
        "approval_assigned", "Assignee", "project_external_approval.assigned / .reassigned (new person)",
        "📄 Approval assigned to you",
        "Approval: {{1}}\nDue: {{2}}\nAssigned by: {{3}}\n\nPlease accept or decline this responsibility.",
        ("Fire NOC", "25 Dec 2026", "Priya Mehta"),
        ("Approval name", "Due date", "Assigned by"),
        link="approval", quick_replies=("Accept", "Decline"),
    ),
    Template(
        "approval_handed_over", "Previous assignee", "project_external_approval.reassigned / .unassigned",
        "❎ Approval handed over",
        "Approval: {{1}}\nNow handled by: {{2}}\n\nYou are no longer responsible for this approval.",
        ("Fire NOC", "Neha Singh"),
        ("Approval name", "New assignee (or Not assigned yet)"),
    ),
    Template(
        # Was `approval_update`, approved as MARKETING (2026-12-07); see
        # assignment_response_notice.
        "approval_status_notice", "Admin, PM, assignee", "project_external_approval.submitted / .decided",
        "📄 Approval status update",
        "Status: {{1}}\nApproval: {{2}}\nUpdated by: {{3}}\nNote: {{4}}\n\n"
        "This is a status update on a project approval you are involved in. "
        "Open SiteOps to see its documents and history.",
        ("Approved", "Fire NOC", "Admin (Suresh Rao)", "Certificate uploaded"),
        ("Submitted / Approved / Rejected", "Approval name", "Who acted", "Note (or -)"),
        link="approval",
    ),
    Template(
        "approval_reminder", "Assignee, Admin when escalated",
        "project_external_approval.due_reminder / .followup_required / .escalated_to_admin",
        "⏰ Approval {{1}}",
        "Approval: {{2}}\nDue: {{3}}\nAssigned to: {{4}}\n\nPlease update its status in SiteOps today.",
        ("due tomorrow", "Fire NOC", "25 Dec 2026", "Neha Singh"),
        ("due tomorrow / overdue / escalated", "Approval name", "Due date", "Assignee"),
        link="approval",
    ),
    # ---- material orders (Materials tab) --------------------------------
    Template(
        "material_order_cancelled", "Vendor primary contact", "material_order.cancelled",
        "❎ Material order cancelled",
        "Order: {{1}}\nWas due on: {{2}}\nReason: {{3}}\nSite contact: {{4}}\n\n"
        "Please don't deliver this order. Call the site contact if you have questions.",
        ("MO1042", "24 Dec 2026", "Ordered from another vendor", "Ravi Kumar, +91 98100 12345"),
        ("Order number", "Delivery date", "Reason", "Supervisor name and phone"),
    ),
    Template(
        "material_order_response", "PM, Supervisor", "material_order.vendor_responded",
        "📦 Vendor answered a material order",
        "Order: {{1}}\nVendor: {{2}}\nAnswer: {{3}}\nNote: {{4}}\n\n"
        "Open the order in SiteOps to see the details.",
        ("MO1042", "Shree Cement Traders (Mukesh)", "Order accepted", "-"),
        ("Order number", "Vendor (contact)", "Order accepted / declined", "Vendor's note (or -)"),
        link="materials",
    ),
    # Reminders around material orders (lead time, delivery day, task moves).
    Template(
        "material_draft_reminder", "PM, Supervisor", "material_order.draft_due",
        "⏰ Material order not sent yet",
        "Order: {{1}}\nFor task: {{2}}\nTask starts: {{3}}\nVendor: {{4}}\nItems ({{5}}): {{6}}\n\n"
        "The vendor usually needs {{7}} days' notice. Please check this draft and send it today.",
        ("MO1044", "T004 Floor screed", "29 Dec 2026", "Shree Cement Traders", "2",
         "Cement (OPC 53) - 50 bag; Sand - 2 brass", "3"),
        ("Order number", "Task code and name", "Task start date", "Vendor (or Not picked yet)", "Number of items",
         "Items and quantities", "Days' notice the vendor needs"),
        link="materials",
    ),
    Template(
        "material_order_changed", "Vendor primary contact", "material_order.changed",
        "✏️ Material order changed",
        "Order: {{1}}\nWhat changed: {{2}}\nBefore: {{3}}\nNow: {{4}}\nSite contact: {{5}}\n\n"
        "Please accept or decline the changed order.",
        ("MO1042", "Delivery date", "24 Dec 2026", "27 Dec 2026", "Ravi Kumar, +91 98100 12345"),
        ("Order number", "What changed", "Before", "Now", "Supervisor name and phone"),
        quick_replies=("Accept", "Decline"),
    ),
    Template(
        "material_task_moved", "PM, Supervisor", "material_order.task_moved",
        "📅 Task moved: check its material order",
        "Order: {{1}}\nVendor: {{2}}\nTask: {{3}}\nTask now starts: {{4}}\nDelivery is still on: {{5}}\n\n"
        "Open the order to move the delivery date, or keep it as it is.",
        ("MO1042", "Shree Cement Traders", "T004 Floor screed", "3 Jan 2027", "29 Dec 2026"),
        ("Order number", "Vendor", "Task code and name", "New task start date", "Current delivery date"),
        link="materials",
    ),
    Template(
        "material_delivery_check", "Supervisor, PM", "material_order.delivery_overdue",
        "❓ Has the material arrived?",
        "Order: {{1}}\nVendor: {{2}}\nWas due on: {{3}}\nItems ({{4}}): {{5}}\n\n"
        "If it has arrived, mark it delivered in SiteOps. If not, please call the vendor.",
        ("MO1042", "Shree Cement Traders (Mukesh)", "24 Dec 2026", "2", "Cement (OPC 53) - 50 bag; Sand - 2 brass"),
        ("Order number", "Vendor (contact)", "Delivery date", "Number of items", "Items and quantities"),
        link="materials",
    ),
    # ---- project and people ----------------------------------------------
    Template(
        "project_added", "Project members (staff)", "project.activated / project.member_added",
        "👋 Added to this project",
        "Your role: {{1}}\nSite: {{2}}\nProject manager: {{3}}\n\n"
        "You will get updates for this project on WhatsApp.",
        ("Supervisor", "Sector 62, Noida", "Priya Mehta, +91 98110 55555"),
        ("Project role", "Site address", "PM name and phone"),
        link="project",
    ),
    Template(
        "role_change_update", "PM, Admin", "project.role_change_requested / _approved / _rejected",
        "👤 Role change {{1}}",
        "Role: {{2}}\nPerson: {{3}}\nReason: {{4}}\n\nOpen SiteOps for details.",
        ("requested", "Supervisor", "Ravi Kumar → Neha Singh", "Ravi moved to Gurgaon site"),
        ("requested / approved / rejected", "Project role", "Current → proposed person", "Reason (or -)"),
        link="project",
    ),
    Template(
        "weekly_project_summary", "PM, Supervisor, Admin", "report.weekly_summary_generated",
        "📊 Weekly summary",
        "Week: {{1}}\nTasks done: {{2}}\nIn progress: {{3}}\nOverdue: {{4}}\nOpen blockers: {{5}}\n\n"
        "Open the full report in SiteOps.",
        ("24-30 Nov", "6", "4", "1", "2"),
        ("Week range", "Tasks done", "In progress", "Overdue", "Open blockers"),
        link="project",
    ),
    Template(
        "project_broadcast", "Chosen audience", "broadcast.message_dispatched",
        "📢 Announcement for the project team",
        "Subject: {{1}}\n\nMessage: {{2}}\n\n"
        "This announcement was sent by {{3}} through Workved SiteOps. Please contact your project manager "
        "if you have any questions about it.",
        ("Site closed Saturday", "The site will be closed for the fire inspection this Saturday.", "Suresh Rao (Admin)"),
        ("Title", "Message", "Sender"),
    ),
]


# ---- material orders: one template per item count ---------------------------
# A template field can't hold line breaks, so each item gets its own "•"
# line: a variant per count (1-5). Longer orders use the _list variant: four
# items, "+N more", and the full list as an attached PDF.
_ITEM_SAMPLES = ("Cement (OPC 53) - 50 bag", "River sand - 2 brass", "Aggregate 20 mm - 3 brass", "Red bricks - 2000 piece", "TMT bar 12 mm - 40 piece")
_MORE_SAMPLE = "3"


def _bullets(first: int, count: int) -> str:
    return "\n".join(f"• {{{{{first + i}}}}}" for i in range(count))


def _item_variants(name, audience, trigger, title, head, head_samples, head_fields, closing, quick_replies) -> list[Template]:
    variants = []
    first = len(head_fields) + 1
    for count in range(1, 6):
        variants.append(Template(
            f"{name}_{count}", audience, f"{trigger} ({count} item{'s' if count > 1 else ''})", title,
            f"{head}\n\nItems:\n{_bullets(first, count)}\n\n{closing}",
            head_samples + _ITEM_SAMPLES[:count], head_fields + tuple(f"Item {i + 1}" for i in range(count)),
            quick_replies=quick_replies,
        ))
    # 6+ items: project name moves into the body, the PDF is the header.
    list_head = "Project: {{1}}\n" + re.sub(r"\{\{(\d+)\}\}", lambda m: f"{{{{{int(m.group(1)) + 1}}}}}", head)
    count_at = len(head_fields) + 2
    variants.append(Template(
        f"{name}_list", audience, f"{trigger} (6+ items, PDF list)", title,
        f"{list_head}\n\nItems ({{{{{count_at}}}}}):\n{_bullets(count_at + 1, 4)}\n"
        f"And {{{{{count_at + 5}}}}} more, in the attached PDF.\n\n{closing}",
        ("Futurex Office",) + head_samples + ("7",) + _ITEM_SAMPLES[:4] + (_MORE_SAMPLE,),
        ("Project name",) + head_fields + ("Number of items",) + tuple(f"Item {i + 1}" for i in range(4)) + ("Number of items not listed",),
        quick_replies=quick_replies, document_header=True,
    ))
    return variants


TEMPLATES += _item_variants(
    "material_order_new", "Vendor primary contact", "material_order.placed", "📦 New material order",
    "Order: {{1}}\nDeliver on: {{2}}\nSite: {{3}}\nSite contact: {{4}}\nNote: {{5}}",
    ("MO1042", "24 Dec 2026", "Sector 62, Noida", "Ravi Kumar, +91 98100 12345", "Deliver before 10 AM"),
    ("Order number", "Delivery date", "Site address", "Supervisor name and phone", "Order note (or -)"),
    "Please accept or decline this order.", ("Accept", "Decline"),
)
TEMPLATES += _item_variants(
    "material_delivery_tomorrow", "Vendor primary contact", "material_order.delivery_reminder", "🚚 Material delivery due tomorrow",
    "Order: {{1}}\nDeliver on: {{2}}\nSite: {{3}}\nSite contact: {{4}}",
    ("MO1042", "24 Dec 2026", "Sector 62, Noida", "Ravi Kumar, +91 98100 12345"),
    ("Order number", "Delivery date", "Site address", "Supervisor name and phone"),
    "Please confirm that you will deliver on time.", ("Will deliver", "Can't deliver"),
)

# ---- material orders: the answer to a vendor's tap ----------------------------
TEMPLATES += [
    Template(
        "material_order_accepted_reply", "Vendor contact who tapped", "vendor_reply.order_accepted",
        "✅ Order accepted",
        "Order: {{1}}\nDeliver on: {{2}}\nSite: {{3}}\nSite contact: {{4}}\n\n"
        "Thank you. The site team has been told. You will get a reminder the day before delivery.",
        ("MO1042", "24 Dec 2026", "Sector 62, Noida", "Ravi Kumar, +91 98100 12345"),
        ("Order number", "Delivery date", "Site address", "Supervisor name and phone"),
    ),
    Template(
        "material_order_declined_reply", "Vendor contact who tapped", "vendor_reply.order_declined",
        "❌ Order declined",
        "Order: {{1}}\nWas due on: {{2}}\nSite contact: {{3}}\n\n"
        "The site team has been told and will call you if needed.",
        ("MO1042", "24 Dec 2026", "Ravi Kumar, +91 98100 12345"),
        ("Order number", "Delivery date", "Supervisor name and phone"),
    ),
    Template(
        "material_delivery_confirmed_reply", "Vendor contact who tapped", "vendor_reply.order_delivery_confirmed",
        "🚚 Delivery confirmed",
        "Order: {{1}}\nDeliver on: {{2}}\nSite: {{3}}\nSite contact: {{4}}\n\n"
        "Thank you. The site team knows you are coming.",
        ("MO1042", "24 Dec 2026", "Sector 62, Noida", "Ravi Kumar, +91 98100 12345"),
        ("Order number", "Delivery date", "Site address", "Supervisor name and phone"),
    ),
    Template(
        "material_delivery_delayed_reply", "Vendor contact who tapped", "vendor_reply.order_delivery_delayed",
        "⚠️ Delivery delay noted",
        "Order: {{1}}\nWas due on: {{2}}\nSite contact: {{3}}\n\n"
        "The site team has been told and will call you to agree a new date.",
        ("MO1042", "24 Dec 2026", "Ravi Kumar, +91 98100 12345"),
        ("Order number", "Delivery date", "Supervisor name and phone"),
    ),
]


def check(template: Template) -> list[str]:
    """Meta's own rules, checked before anything is sent."""
    errors = []
    body = template.body_text
    numbers = [int(n) for n in re.findall(r"\{\{(\d+)\}\}", body)]
    if sorted(set(numbers)) != list(range(1, len(set(numbers)) + 1)) or numbers != sorted(numbers):
        errors.append(f"variables must be numbered 1..N in order, got {numbers}")
    if len(set(numbers)) != len(template.samples) or len(template.samples) != len(template.fields):
        errors.append(f"{len(set(numbers))} variables, {len(template.samples)} samples, {len(template.fields)} fields")
    if re.match(r"^\{\{", body) or re.search(r"\}\}\s*$", body):
        errors.append("body must not start or end with a variable")
    if re.search(r"\}\}\s*\{\{", body):
        errors.append("two variables next to each other")
    if len(body) > 1024:
        errors.append(f"body is {len(body)} characters (max 1024)")
    if re.search(r"password|login|log in|otp", body, re.I):
        errors.append("Utility templates must not mention password / login / OTP")
    if not re.fullmatch(r"[a-z0-9_]{1,512}", template.name):
        errors.append("name must be lowercase letters, digits and underscores")
    return errors


def build_request(template: Template, header_handle: str = "SAMPLE_PDF_HANDLE") -> dict:
    header = (
        {"type": "HEADER", "format": "DOCUMENT", "example": {"header_handle": [header_handle]}}
        if template.document_header else
        {"type": "HEADER", "format": "TEXT", "text": HEADER, "example": {"header_text": [HEADER_SAMPLE]}}
    )
    components: list[dict] = [
        header,
        {"type": "BODY", "text": template.body_text, "example": {"body_text": [list(template.samples)]}},
        {"type": "FOOTER", "text": FOOTER},
    ]
    buttons: list[dict] = [{"type": "QUICK_REPLY", "text": text} for text in template.quick_replies]
    if template.link:
        url = LINKS[template.link]
        buttons.append({
            "type": "URL", "text": OPEN_BUTTON, "url": url,
            "example": [url.replace("{{1}}", SAMPLE_PROJECT_CODE)],
        })
    if buttons:
        components.append({"type": "BUTTONS", "buttons": buttons})
    return {"name": template.name, "language": LANGUAGE, "category": CATEGORY, "components": components}


def _sample_pdf() -> bytes:
    """A one-page PDF for Meta's review of document-header templates."""
    text = "BT /F1 18 Tf 72 760 Td (Material order MO1042 - full item list) Tj ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(text)} >>\nstream\n{text}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = "%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    return out.encode()


def upload_sample_pdf(token: str, version: str) -> str | None:
    """Meta's Resumable Upload API: the handle a document header's example needs."""
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen

    ok, data = graph("GET", f"https://graph.facebook.com/{version}/debug_token?input_token={token}", token)
    app_id = (data.get("data") or {}).get("app_id") if ok else None
    if not app_id:
        print(f"Could not find the Meta app id: {data.get('message')}")
        return None
    pdf = _sample_pdf()
    ok, data = graph("POST", f"https://graph.facebook.com/{version}/{app_id}/uploads?file_name=item-list.pdf"
                             f"&file_length={len(pdf)}&file_type=application/pdf", token)
    if not ok:
        print(f"Could not start the sample upload: {data.get('message')}")
        return None
    try:
        with urlopen(Request(f"https://graph.facebook.com/{version}/{data['id']}", data=pdf, method="POST",
                             headers={"Authorization": f"OAuth {token}", "file_offset": "0"}), timeout=60) as response:
            return json.loads(response.read()).get("h")
    except HTTPError as exc:
        print(f"Sample upload failed: {exc.read().decode(errors='replace')}")
        return None


def read_env(key: str) -> str:
    if os.environ.get(key):
        return os.environ[key]
    env_file = REPO_ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            name, _, value = line.partition("=")
            if name.strip() == key:
                return value.strip().strip('"').strip("'")
    return ""


def graph(method: str, url: str, token: str, payload: dict | None = None) -> tuple[bool, dict]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8") if payload is not None else None,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return True, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return False, json.loads(exc.read() or b"{}").get("error", {})
        except json.JSONDecodeError:
            return False, {"message": f"HTTP {exc.code}"}
    except urllib.error.URLError as exc:
        return False, {"message": f"network error: {exc.reason}"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--waba-id", help="WhatsApp Business Account ID (not the Phone Number ID)")
    parser.add_argument("--only", action="append", choices=[t.name for t in TEMPLATES], help="Just this template (repeatable)")
    parser.add_argument("--dry-run", action="store_true", help="Print the requests without sending anything")
    parser.add_argument("--status", action="store_true", help="Show each template's review status in Meta")
    args = parser.parse_args()

    selected = [t for t in TEMPLATES if not args.only or t.name in args.only]
    problems = {t.name: check(t) for t in selected}
    problems = {name: errors for name, errors in problems.items() if errors}
    if problems:
        print("Templates break Meta's rules - nothing sent:")
        for name, errors in problems.items():
            for error in errors:
                print(f"  - {name}: {error}")
        return 1

    if args.dry_run:
        for template in selected:
            print(json.dumps(build_request(template), indent=2, ensure_ascii=False), end="\n\n")
        print(f"{len(selected)} templates pass the checks.")
        return 0

    if not args.waba_id:
        parser.error("--waba-id is required unless --dry-run")
    token = read_env("WHATSAPP_ACCESS_TOKEN")
    if not token:
        print("WHATSAPP_ACCESS_TOKEN is not set (environment or repo-root .env).")
        return 1
    base = f"https://graph.facebook.com/{read_env('WHATSAPP_API_VERSION') or 'v21.0'}/{args.waba_id}/message_templates"

    if args.status:
        ok, data = graph("GET", f"{base}?fields=name,status,category,rejected_reason&limit=500", token)
        if not ok:
            print(f"FAILED: {data.get('message')}")
            return 1
        found = {row["name"]: row for row in data.get("data", [])}
        for template in selected:
            row = found.get(template.name)
            if row is None:
                print(f"{template.name:30} not created")
            else:
                reason = row.get("rejected_reason")
                extra = f" ({reason})" if reason and reason != "NONE" else ""
                print(f"{template.name:30} {row['status']:10} {row['category']}{extra}")
        return 0

    handle = "SAMPLE_PDF_HANDLE"
    if any(t.document_header for t in selected):
        handle = upload_sample_pdf(token, read_env("WHATSAPP_API_VERSION") or "v21.0")
        if not handle:
            return 1
    failures = 0
    for template in selected:
        ok, data = graph("POST", base, token, build_request(template, handle))
        if ok:
            print(f"{template.name}: submitted (status={data.get('status')}, category={data.get('category')})")
        else:
            failures += 1
            detail = data.get("error_user_msg") or data.get("message")
            print(f"{template.name}: FAILED: {detail} (code {data.get('code')}, subcode {data.get('error_subcode')})")
    print(f"\n{len(selected) - failures} of {len(selected)} submitted. Check review status with --status.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
