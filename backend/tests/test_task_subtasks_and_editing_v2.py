"""Subtasks (template -> project -> live checklist, and the rule that a task
can't be handed in with open subtasks) and editing a running project's
tasks (details, what a task waits on, revised handover).

Reuses the running-project harness of `test_task_reschedule_v2`
(T001 -> T002 -> T003, Admin / PM / Supervisor / outsider / internal)."""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.execution_models import Task, TaskDependency, TaskSubtask
from app.project_models import V2AuditEvent, V2ProjectMembership
from app.services.task_subtasks import subtask_counts
from app.template_models import V2TemplateTask
from app.models import EmployeeProfile
from tests.test_task_reschedule_v2 import ADMIN_ID, INTERNAL_ID, TaskRescheduleApiTests


class SubtaskAndEditingTests(TaskRescheduleApiTests):
    # Only this class's own tests: the harness's reschedule tests already
    # run in their own module.
    locals().update({name: None for name in dir(TaskRescheduleApiTests) if name.startswith("test_")})

    def setUp(self):
        super().setUp()
        with self.Session.begin() as session:
            t001 = session.scalar(select(V2TemplateTask).where(V2TemplateTask.code == "T001"))
            t001.subtasks = ["Measure the site", "Draw the layout"]

    def base(self, project_id, task_id):
        return f"/api/v2/projects/{project_id}/tasks/{task_id}"

    def add_internal_member(self, project_id):
        with self.Session.begin() as session:
            employee = session.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == INTERNAL_ID))
            session.add(V2ProjectMembership(project_id=uuid.UUID(project_id), employee_id=employee.id, project_role="internal_employee", assigned_by=ADMIN_ID, assignment_reason="Joins the crew."))

    # ---- subtasks ---------------------------------------------------------

    def test_template_subtasks_become_a_live_checklist(self):
        project = self.activate_project()
        t1 = self.task_t001(project["id"])
        response = self.client.get(f"{self.base(project['id'], t1.id)}/subtasks")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([(row["title"], row["done"], row["from_template"]) for row in response.json()],
                         [("Measure the site", False, True), ("Draw the layout", False, True)])
        with self.Session() as session:
            counts = subtask_counts(session, uuid.UUID(project["id"]))
        self.assertEqual(counts, {t1.id: (0, 2)})

    def test_supervisor_shapes_the_checklist(self):
        project = self.activate_project()
        t2 = self.task_by_code(project["id"], "T002")
        self.act_as_supervisor()
        rows = self.client.post(f"{self.base(project['id'], t2.id)}/subtasks", json={"titles": ["Order tiles", "  ", "Lay tiles"]}).json()
        self.assertEqual([row["title"] for row in rows], ["Order tiles", "Lay tiles"])
        rows = self.client.patch(f"{self.base(project['id'], t2.id)}/subtasks/{rows[0]['id']}", json={"title": "Order floor tiles"}).json()
        self.assertEqual(rows[0]["title"], "Order floor tiles")
        rows = self.client.put(f"{self.base(project['id'], t2.id)}/subtasks/order", json={"ids": [rows[1]["id"], rows[0]["id"]]}).json()
        self.assertEqual([row["title"] for row in rows], ["Lay tiles", "Order floor tiles"])
        rows = self.client.delete(f"{self.base(project['id'], t2.id)}/subtasks/{rows[0]['id']}").json()
        self.assertEqual([row["title"] for row in rows], ["Order floor tiles"])
        with self.Session() as session:
            actions = [row.action for row in session.scalars(select(V2AuditEvent).where(V2AuditEvent.entity_id == t2.id))]
            self.assertIn("TASK_SUBTASKS_ADDED", actions)
            self.assertIn("TASK_SUBTASK_REMOVED", actions)

    def test_team_member_ticks_off_but_cannot_reshape(self):
        project = self.activate_project()
        self.add_internal_member(project["id"])
        t1 = self.task_t001(project["id"])
        first = self.client.get(f"{self.base(project['id'], t1.id)}/subtasks").json()[0]
        self.act_as_internal()
        rows = self.client.patch(f"{self.base(project['id'], t1.id)}/subtasks/{first['id']}", json={"done": True}).json()
        self.assertTrue(rows[0]["done"])
        self.assertEqual(rows[0]["done_by_name"], "Internal One")
        self.assertEqual(self.client.post(f"{self.base(project['id'], t1.id)}/subtasks", json={"titles": ["More"]}).status_code, 403)
        self.act_as_outsider()
        self.assertEqual(self.client.patch(f"{self.base(project['id'], t1.id)}/subtasks/{first['id']}", json={"done": False}).status_code, 403)

    def test_a_task_cannot_be_handed_in_with_open_subtasks(self):
        project = self.activate_project()
        t1 = self.task_t001(project["id"])
        status_url = f"{self.base(project['id'], t1.id)}/status"
        self.assertEqual(self.client.post(status_url, json={"target_status": "ready"}).status_code, 200)
        self.assertEqual(self.client.post(status_url, json={"target_status": "in_progress"}).status_code, 200)
        blocked = self.client.post(status_url, json={"target_status": "submitted"})
        self.assertEqual(blocked.status_code, 409, blocked.text)
        self.assertIn("Finish the 2 open subtasks first", blocked.text)
        for row in self.client.get(f"{self.base(project['id'], t1.id)}/subtasks").json():
            self.client.patch(f"{self.base(project['id'], t1.id)}/subtasks/{row['id']}", json={"done": True})
        # Subtasks no longer stand in the way (what's left is the usual
        # progress-update rule for handing work in).
        self.assertNotIn("subtask", self.client.post(status_url, json={"target_status": "submitted"}).text)

    def test_a_cancelled_tasks_checklist_is_frozen(self):
        project = self.activate_project()
        t1 = self.task_t001(project["id"])
        self.client.post(f"{self.base(project['id'], t1.id)}/status", json={"target_status": "cancelled", "reason": "Not needed."})
        self.assertEqual(self.client.post(f"{self.base(project['id'], t1.id)}/subtasks", json={"titles": ["x"]}).status_code, 409)

    def test_a_task_added_after_start_can_bring_subtasks(self):
        project = self.activate_project()
        t1 = self.task_t001(project["id"])
        response = self.client.post(f"/api/v2/projects/{project['id']}/running-tasks", json={
            "title": "False ceiling", "phase": "Setup", "category": "Site", "planned_start_date": t1.planned_start_date.isoformat(),
            "planned_end_date": t1.planned_end_date.isoformat(), "reason": "Client asked.", "subtasks": ["Frame", "Board"],
        })
        self.assertEqual(response.status_code, 201, response.text)
        rows = self.client.get(f"{self.base(project['id'], response.json()['task_id'])}/subtasks").json()
        self.assertEqual([row["title"] for row in rows], ["Frame", "Board"])

    # ---- editing tasks ----------------------------------------------------

    def test_pm_edits_task_details_with_an_audit_row(self):
        project = self.activate_project()
        t2 = self.task_by_code(project["id"], "T002")
        self.act_as_pm()
        response = self.client.patch(self.base(project["id"], t2.id), json={"title": "Wiring, first fix", "description": "Use 2.5mm cable", "evidence_required": True, "reason": "Scope clarified"})
        self.assertEqual(response.status_code, 200, response.text)
        with self.Session() as session:
            task = session.get(Task, t2.id)
            self.assertEqual((task.title, task.description, task.evidence_required), ("Wiring, first fix", "Use 2.5mm cable", True))
            audit = session.scalar(select(V2AuditEvent).where(V2AuditEvent.action == "TASK_DETAILS_UPDATED"))
            self.assertEqual(audit.before_json["title"], "Task T002")
            self.assertEqual(audit.reason, "Scope clarified")
        self.assertEqual(self.client.patch(self.base(project["id"], t2.id), json={"title": "  "}).status_code, 422)

    def test_team_member_cannot_edit_details(self):
        project = self.activate_project()
        self.add_internal_member(project["id"])
        t2 = self.task_by_code(project["id"], "T002")
        self.act_as_internal()
        self.assertEqual(self.client.patch(self.base(project["id"], t2.id), json={"title": "Mine"}).status_code, 403)

    def test_supervisor_changes_what_a_task_waits_on(self):
        project = self.activate_project()
        t1, t3 = self.task_t001(project["id"]), self.task_by_code(project["id"], "T003")
        self.act_as_supervisor()
        added = self.client.post(f"{self.base(project['id'], t3.id)}/predecessors", json={"predecessor_task_id": str(t1.id)})
        self.assertEqual(added.status_code, 201, added.text)
        self.assertEqual(self.client.post(f"{self.base(project['id'], t3.id)}/predecessors", json={"predecessor_task_id": str(t1.id)}).status_code, 409)
        # T003 is after T001, so T001 waiting on T003 would loop.
        loop = self.client.post(f"{self.base(project['id'], t1.id)}/predecessors", json={"predecessor_task_id": str(t3.id)})
        self.assertEqual(loop.status_code, 422)
        self.assertIn("loop", loop.text)
        removed = self.client.delete(f"{self.base(project['id'], t3.id)}/predecessors/{t1.id}")
        self.assertEqual(removed.status_code, 200, removed.text)
        with self.Session() as session:
            self.assertIsNone(session.scalar(select(TaskDependency).where(TaskDependency.predecessor_task_id == t1.id, TaskDependency.successor_task_id == t3.id)))

    def test_a_started_task_cannot_be_given_a_new_wait(self):
        project = self.activate_project()
        t1, t2 = self.task_t001(project["id"]), self.task_by_code(project["id"], "T002")
        self.client.post(f"{self.base(project['id'], t1.id)}/status", json={"target_status": "ready"})
        self.client.post(f"{self.base(project['id'], t1.id)}/status", json={"target_status": "in_progress"})
        response = self.client.post(f"{self.base(project['id'], t1.id)}/predecessors", json={"predecessor_task_id": str(t2.id)})
        self.assertEqual(response.status_code, 409)

    # ---- project -----------------------------------------------------------

    def test_running_project_handover_can_be_revised(self):
        project = self.activate_project()
        self.act_as_pm()
        response = self.client.patch(f"/api/v2/projects/{project['id']}", json={"target_handover_date": "2026-10-01", "reason": "Client agreed a later handover"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["target_handover_date"], "2026-10-01")
        self.act_as_admin()
        draft = self.create_draft(project_name="Second")
        response = self.client.patch(f"/api/v2/projects/{draft['id']}", json={"target_handover_date": "2026-10-01", "reason": "Try on a draft"})
        self.assertEqual(response.status_code, 409)


del TaskRescheduleApiTests  # keep the harness's own tests from running twice here
