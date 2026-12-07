# WhatsApp Starter Templates

The templates to create in **WhatsApp Manager -> Message templates -> Create template**.
The code (`backend/app/services/message_templates.py`) sends exactly these names and
fields, so copy them exactly.

## Settings for every template

| Setting | Value |
|---|---|
| Category | **Utility** |
| Type | Default (text only, no header, no buttons) |
| Language | **English** (`en`) - not English (US) |
| Variable type | **Number** (`{{1}}`, `{{2}}`, ...) |
| Name | Exactly as written below (lowercase, underscores) |

When Meta asks for **sample values**, use the samples given for each template.

Meta rules the bodies below already follow: a body must not start or end with a
variable, and variables are numbered in the order they appear.

---

## 1. `task_status_update`

Sent to the project's PM and Supervisor when a task changes status.

**Body**

```
SiteOps update for project {{1}}: task {{2}} has moved from {{3}} to {{4}}. Note: {{5}}. Open SiteOps for details.
```

| Variable | Field | Sample |
|---|---|---|
| `{{1}}` | Project name | Futurex Office |
| `{{2}}` | Task code and name | T003 - Flooring |
| `{{3}}` | Previous status | Ready |
| `{{4}}` | New status | In progress |
| `{{5}}` | Reason (or `-`) | Material delivered |

---

## 2. `task_approval_decision`

Sent when the PM approves or rejects a submitted task (Admin is copied).

**Body**

```
SiteOps: task {{1}} on project {{2}} has been {{3}}. Remarks: {{4}}. Open SiteOps for details.
```

| Variable | Field | Sample |
|---|---|---|
| `{{1}}` | Task code and name | T003 - Flooring |
| `{{2}}` | Project name | Futurex Office |
| `{{3}}` | Decision | Approved |
| `{{4}}` | Remarks (or `-`) | Finish quality is good |

---

## 3. `task_blocker_alert`

Sent when someone raises a blocker on a task.

**Body**

```
SiteOps alert: a blocker was raised on task {{1}} (project {{2}}). Type: {{3}}. Details: {{4}}. Please review it in SiteOps.
```

| Variable | Field | Sample |
|---|---|---|
| `{{1}}` | Task code and name | T003 - Flooring |
| `{{2}}` | Project name | Futurex Office |
| `{{3}}` | Blocker type | Material shortage |
| `{{4}}` | Description | Tiles not delivered yet |

---

## 4. `task_delay_recorded`

Sent when a delay is recorded on a task.

**Body**

```
SiteOps: task {{1}} on project {{2}} has a delay of {{3}} day(s) recorded. Responsibility: {{4}}. Please review it in SiteOps.
```

| Variable | Field | Sample |
|---|---|---|
| `{{1}}` | Task code and name | T003 - Flooring |
| `{{2}}` | Project name | Futurex Office |
| `{{3}}` | Delay in days | 2 |
| `{{4}}` | Responsibility | Vendor |

---

## 5. `task_vendor_assigned`

Sent to the vendor's primary contact when they are assigned a task. They reply on
WhatsApp to accept or decline.

**Body**

```
SiteOps: you have been assigned task {{1}} on project {{2}}. Reply ACCEPT {{3}} to accept this job, or reply DECLINE followed by the same code to decline.
```

| Variable | Field | Sample |
|---|---|---|
| `{{1}}` | Task code and name | T003 - Flooring |
| `{{2}}` | Project name | Futurex Office |
| `{{3}}` | Reply code | 1A2B3C4D |

---

## 6. `task_sla_overdue`

Daily reminder (06:30 IST) for a task that passed its due date and is still open.

**Body**

```
SiteOps reminder: task {{1}} on project {{2}} was due on {{3}} and is still open. Please update it in SiteOps today.
```

| Variable | Field | Sample |
|---|---|---|
| `{{1}}` | Task code and name | T003 - Flooring |
| `{{2}}` | Project name | Futurex Office |
| `{{3}}` | Due date | 05 Nov 2026 |

---

## 7. `external_approval_assigned`

Sent to the employee assigned an external approval (e.g. Fire NOC). They reply on
WhatsApp to accept or decline.

**Body**

```
SiteOps: you have been assigned the approval {{1}} for project {{2}}, due {{3}}. Reply GATEACCEPT {{4}} to accept, or reply GATEDECLINE followed by the same code to decline.
```

| Variable | Field | Sample |
|---|---|---|
| `{{1}}` | Approval name | Fire NOC |
| `{{2}}` | Project name | Futurex Office |
| `{{3}}` | Due date | 25 Dec 2026 |
| `{{4}}` | Reply code | A1B2C3D4 |

---

## 8. `project_broadcast_announcement`

Sent when an Admin sends a broadcast from the Broadcasts page.

**Body**

```
SiteOps announcement for project {{1}}: {{2}}. {{3}} - Sent by your SiteOps admin.
```

| Variable | Field | Sample |
|---|---|---|
| `{{1}}` | Project name | Futurex Office |
| `{{2}}` | Broadcast title | Site closed Saturday |
| `{{3}}` | Broadcast message | The site will be closed for inspection this Saturday. |

---

## 9. `snag_assigned`

Sent to the person a snag is tagged to (a small leftover job on a project).
**Off by default**: set `SNAG_WHATSAPP_ENABLED=true` on the backend only after
Meta approves this template. Until then people see their snags under
"Tagged to you" in SiteOps.

**Body**

```
SiteOps: {{1}} tagged you on a snag: {{2}} at project {{3}} (area: {{4}}). Open SiteOps to see the details and mark it done.
```

| Variable | Field | Sample |
|---|---|---|
| `{{1}}` | Who tagged them | Deepak S |
| `{{2}}` | Snag title | Touch up paint near cabin 3 door |
| `{{3}}` | Project name | Futurex Office |
| `{{4}}` | Area (or `-`) | Cabin 3 |

---

## 10. `target_set`

Sent to a task's Site Supervisor and its assigned support staff when someone
sets a target date on the task. **Off by default**: set
`TARGET_WHATSAPP_ENABLED=true` on the backend only after Meta approves this
template. Until then targets show in SiteOps (Execution calendar, 3-Day Board,
project Overview).

**Body**

```
SiteOps: {{1}} set a target for task {{2}} on project {{3}}: finish by {{4}}. Open SiteOps for the details.
```

| Variable | Field | Sample |
|---|---|---|
| `{{1}}` | Who set it | Prachi K |
| `{{2}}` | Task code and name | T003 - Flooring |
| `{{3}}` | Project name | Futurex Office |
| `{{4}}` | Target date | 28 Nov 2026 |

---

## 11-13. Welcome messages (created through the API, 2026-12-01)

These three differ from #1-#10: each has a **header**, **footer** and
(for staff) a **button**. `*text*` is WhatsApp bold. They were created with
the Graph API rather than by hand; to recreate one, use exactly this.

| Setting | Value (all three) |
|---|---|
| Category | Utility |
| Language | English (`en`) |
| Header | Text: `Welcome to Workved SiteOps` |
| Footer | `Workved SiteOps` |

### 11. `siteops_welcome_staff`

New Admin or Internal Employee.

```
Hi {{1}} 👋

Your Workved SiteOps account has been created. You've been added as *{{2}}*.

*Account email:* {{3}}

Use the button below to open SiteOps with this email.
```

Button: Visit website, **static**, `Open SiteOps` -> `https://sitepilot-brown.vercel.app/`

### 12. `siteops_welcome_login`

New **Project Manager or Supervisor**.

```
Hi {{1}} 👋

Your Workved SiteOps account has been created. You've been added as *{{2}}*.

*Account email:* {{3}}

Tap *Set up account* below to finish setting up your account. The link works once and expires in 7 days.
```

Button: Visit website, **dynamic**, `Set up account` ->
`https://sitepilot-brown.vercel.app/?view=account-setup&token={{1}}`
(the code fills `{{1}}` with the one-time token).

| Variable (#11, #12) | Field | Sample |
|---|---|---|
| `{{1}}` | Name | Priya Sharma |
| `{{2}}` | Role | Project Manager |
| `{{3}}` | Account email | priya@workved.com |

### 13. `siteops_welcome_vendor`

A vendor's contact person when the vendor is created, or a contact added in
Communication Hub. No button - vendors don't sign in.

```
Hi {{1}} 👋

*{{2}}* is now registered as a vendor partner with Workved.

You'll receive task assignments, schedule reminders and site updates on this number. Please save it so you don't miss them.
```

| Variable | Field | Sample |
|---|---|---|
| `{{1}}` | Contact name | Ravi Kumar |
| `{{2}}` | Vendor company | Electrical Co |

**Avoid the words "password" and "login" in these.** The first version used
them and Meta rejected both staff templates as INCORRECT_CATEGORY: it treats
password/login messages as Authentication, which only allows fixed one-time
code templates. The set-password page itself (behind the button) can say
anything.

**Turning #11-#13 on:** once all three are approved, set
`WELCOME_WHATSAPP_ENABLED=true` on Render. Until then nothing is sent. If the
site moves off `sitepilot-brown.vercel.app`, the button URLs must be edited in
Meta (which sends them back for review).

---

## v2 templates (submitted 2026-12-05)

31 redesigned templates replace #1-#8 and fill in every event that had no
template. They are defined, checked and submitted by
`tools/siteops_templates_v2.py`, which is the exact Meta text; read it there
rather than copying it here.

- **Shape:** header `Project: {{1}}` (project name), a bold emoji title,
  `Label: value` lines, one action sentence, footer `Workved SiteOps`.
- **Buttons:** staff messages get *Open in SiteOps*, linking to
  `?tab=execution&project=<code>` (approvals add `&pane=approvals`;
  project-level messages use `?tab=projects`). Vendors have no portal access,
  so theirs never have it. Messages that need an answer have *Accept* /
  *Decline* quick replies that send `ACCEPT <code>` / `GATEACCEPT <code>` back.
- **Backend:** `message_templates.V2_TEMPLATES` (plus per-recipient versions in
  `V2_AUDIENCE_TEMPLATES`) and `whatsapp_message_fields.py`.
  `tests/test_whatsapp_templates_v2.py` fails if the backend and the script
  disagree.
- **Replies to someone's own message** (vendor ACCEPT/DECLINE, employee gate
  commands) are free-form text, not templates: WhatsApp allows that within 24
  hours of their message, with no approval and no charge.

**Status 2026-12-07:** all 31 approved. Meta approved `assignment_response`,
`approval_update` and `project_broadcast` as **Marketing** (higher price,
per-person limits). The first two were resubmitted as Utility under new names,
`assignment_response_notice` and `approval_status_notice`, with a fixed title
instead of a title made of a variable; the backend sends the new names. The
old two stay in Meta unused. `project_broadcast` is an announcement, so
Marketing is accepted for it. Test sends of `task_status_changed`,
`task_assigned_vendor`, `vendor_task_dates_changed` and `approval_assigned`,
built by the backend's `render_components`, were accepted by Meta.

**Turning v2 on:** check every template is approved
(`python3 tools/siteops_templates_v2.py --waba-id 350871471452682 --status`),
then add `WHATSAPP_TEMPLATES_V2=true` in the Render dashboard (it is not in
`render.yaml`). Until then the v1 templates
above are sent. Changing a template in Meta means changing it in the script
and the registry together.

---

## 14. `siteops_admin_daily_urgent`

The 5 PM IST urgent digest, the only routine message Admins and Super Admins
get (`backend/app/services/admin_daily_digest.py`). One per project, and only
for a project with something urgent. Submitted to Meta through the API on
2026-12-05 (template id 2329403767847665), approved the same day.

| Setting | Value |
|---|---|
| Category | Utility |
| Language | English (`en`) |
| Header | Text: `Daily urgent update` |
| Footer | `Workved SiteOps` |

```
*Project: {{1}}*
Status as of 5 PM, {{2}}.

*Delayed tasks:* {{3}}
*Most delayed:* {{4}}
*Delays reported today:* {{5}}
*Overdue approvals:* {{6}}
*Escalated (no update):* {{7}}

Please review these in SiteOps and follow up with the project team.
```

Button: Visit website, **dynamic**, `Open in SiteOps` ->
`https://sitepilot-brown.vercel.app/?tab=projects&project={{1}}`
(the code fills `{{1}}` with the project code).

| Variable | Field | Sample |
|---|---|---|
| `{{1}}` | Project name | Sharma Villa |
| `{{2}}` | Date | 05 Dec 2026 |
| `{{3}}` | Delayed tasks (open, past planned end) | 3 |
| `{{4}}` | Most-delayed task | T012 Tiling - 6 days late |
| `{{5}}` | Delays recorded today | 1 |
| `{{6}}` | External approvals past due, undecided | 1 |
| `{{7}}` | Tasks/approvals escalated to Admin, still open | 0 |

**Who gets messages instantly instead:** Admins only get these right away:
a gate submitted for their decision, a task review or approval that nobody
on the project can do, a gate assigned to them by name, their own welcome
or offboarding notice, and replies to their own WhatsApp commands.

**Turning #14 on:** once approved, set `ADMIN_DAILY_DIGEST_ENABLED=true` on
Render. Admins stop getting routine messages as soon as this code deploys,
even before the digest is switched on.

---

## Notes

- **Replies (ACCEPT / GATEACCEPT)** only work once Meta's webhook reaches the
  backend (Checkpoint 8). Locally that needs a public tunnel; on Render it works
  directly.
- **Meta may change the category** of a template (for example broadcast to
  Marketing). That still sends, but Marketing messages cost more and have stricter
  limits.
- **Every other notification** still uses its old template name, which does not
  exist in Meta yet, so those fail with a template error and are not retried.
  They get templates in Checkpoint 12.
- Changing a template's body or variables in Meta means it goes back for review,
  and the matching `variable_order` in `message_templates.py` must change with it.
