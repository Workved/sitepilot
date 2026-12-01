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

## 11. `siteops_welcome_staff`

Sent to a new Admin or Internal Employee when they are added in User
Management. Draft wording - final copy to be designed.

**Body**

```
Hi {{1}}, welcome to Workved SiteOps! You have been added as {{2}}. Sign in at the SiteOps portal with {{3}} using Google or the password your Admin gives you.
```

| Variable | Field | Sample |
|---|---|---|
| `{{1}}` | Name | Priya Sharma |
| `{{2}}` | Role | Internal Employee |
| `{{3}}` | Login email | priya@workved.com |

---

## 12. `siteops_welcome_login`

Sent to a new **Project Manager or Supervisor**. Same body as #11, plus a
button that opens a one-time page where they choose their password (works
once, for 7 days).

**Body**

```
Hi {{1}}, welcome to Workved SiteOps! You have been added as {{2}}. Your login email is {{3}}. Tap below to set your password, or sign in with Google using the same email.
```

| Variable | Field | Sample |
|---|---|---|
| `{{1}}` | Name | Priya Sharma |
| `{{2}}` | Role | Project Manager |
| `{{3}}` | Login email | priya@workved.com |

**Button** - add one *Call to action -> Visit website* button:

| Setting | Value |
|---|---|
| Button text | Set password |
| URL type | **Dynamic** |
| URL | `<FRONTEND_URL>/?view=account-setup&token={{1}}` (the Render `FRONTEND_URL`, e.g. `https://siteops.example.com/?view=account-setup&token={{1}}`) |
| Sample | `abc123` |

The code fills in the `{{1}}` at the end of the URL with the one-time token.

---

## 13. `siteops_welcome_vendor`

Sent to a vendor contact when a vendor is created (to its contact person) or a
contact is added in Communication Hub. No login - vendors don't sign in.

**Body**

```
Hi {{1}}, welcome to Workved SiteOps! {{2}} is now registered with us. You will get task assignments, reminders and updates from Workved on this number.
```

| Variable | Field | Sample |
|---|---|---|
| `{{1}}` | Contact name | Ravi Kumar |
| `{{2}}` | Vendor company | Electrical Co |

**Turning #11-#13 on:** once all three are approved, set
`WELCOME_WHATSAPP_ENABLED=true` on Render. Until then nothing is sent, so
nobody gets a late welcome. Keep the wording clearly about the account so
Meta keeps them in **Utility** - welcome copy that reads promotional gets
moved to Marketing.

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
