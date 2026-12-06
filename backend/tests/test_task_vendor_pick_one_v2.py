"""Picking the vendors for one task, out of several of the same trade on the
project (e.g. 5 flooring vendors, only one or two do the 10 December
flooring): Supervisors can assign too, a task can have several vendors, a
vendor can be swapped in one step, the same vendor can't be assigned twice,
and only the task's own vendors hear about the task.

Reuses the harness of `test_task_vendor_assignment_v2` (T001 is an
Electrical task; "Electrical Co" and "Soon Inactive Co" are both Electrical
vendors)."""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.execution_models import OutboxEvent
from app.models import User, UserRole
from app.project_models import V2AuditEvent
from app.services.message_dispatch import MessageDispatchService
from app.vendor_models import TaskVendorAssignment, V2VendorContact
from tests.test_task_vendor_assignment_v2 import SUPERVISOR_ID, TaskVendorAssignmentApiTests


class PickOneVendorTests(TaskVendorAssignmentApiTests):
    # Only this class's own tests: the harness's tests run in their own module.
    locals().update({name: None for name in dir(TaskVendorAssignmentApiTests) if name.startswith("test_")})

    def setUp(self):
        super().setUp()
        self.project = self.activate_project()
        self.task = self.task_by_code(self.project["id"], "T001")
        self.second_id = self.vendor_soon_inactive_id  # another Electrical vendor
        for vendor_id in (self.vendor_electrical_id, self.second_id, self.vendor_plumbing_id):
            self.assertEqual(self.map_vendor(self.project["id"], vendor_id).status_code, 200)
        with self.Session.begin() as session:
            session.add_all([
                V2VendorContact(vendor_id=self.vendor_electrical_id, name="Ravi", phone="9000000001", is_primary=True),
                V2VendorContact(vendor_id=self.second_id, name="Sunil", phone="9000000004", is_primary=True),
            ])

    def act_as_supervisor(self):
        self.act_as(User(id=SUPERVISOR_ID, name="Supervisor", email="supervisor@example.com", role=UserRole.supervisor, active=True))

    def url(self, suffix=""):
        return f"/api/v2/projects/{self.project['id']}/tasks/{self.task.id}/vendor-assignment{suffix}"

    def live(self):
        with self.Session() as session:
            return [row.vendor_id for row in session.scalars(select(TaskVendorAssignment).where(
                TaskVendorAssignment.task_id == self.task.id, TaskVendorAssignment.ends_at.is_(None)))]

    def test_project_vendor_list_says_each_vendors_trade(self):
        rows = self.client.get(f"/api/v2/projects/{self.project['id']}/vendors").json()
        trades = {row["vendor_name"]: row["capability_categories"] for row in rows}
        self.assertEqual(trades["Electrical Co"], ["Electrical"])
        self.assertEqual(trades["Plumbing Co"], ["Plumbing"])

    def test_supervisor_picks_one_of_several_same_trade_vendors(self):
        self.act_as_supervisor()
        response = self.client.post(self.url(), json={"vendor_id": str(self.second_id)})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.live(), [self.second_id])
        with self.Session() as session:
            audit = session.scalar(select(V2AuditEvent).where(V2AuditEvent.action == "VENDOR_TASK_ASSIGNED"))
            self.assertEqual(audit.actor_user_id, SUPERVISOR_ID)

    def test_only_the_assigned_vendor_hears_about_the_task(self):
        self.client.post(self.url(), json={"vendor_id": str(self.second_id)})
        with self.Session() as session:
            from app.execution_models import Task
            task = session.get(Task, self.task.id)
            phones = [r.phone for r in MessageDispatchService(session)._resolve_vendor_recipient_for_task(task)]
            event = session.scalar(select(OutboxEvent).where(OutboxEvent.event_type == "task.vendor_assigned"))
            assigned_phones = [r.phone for r in MessageDispatchService(session)._resolve_vendor_task_event_recipients(event)]
        self.assertEqual(phones, ["9000000004"])  # day-before reminder: Sunil only, not Ravi
        self.assertEqual(assigned_phones, ["9000000004"])

    def test_several_vendors_can_share_a_task(self):
        first = self.client.post(self.url(), json={"vendor_id": str(self.vendor_electrical_id)})
        second = self.client.post(self.url(), json={"vendor_id": str(self.second_id)})
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(sorted(map(str, self.live())), sorted([str(self.vendor_electrical_id), str(self.second_id)]))
        # The harness has neither the execution router nor every table the
        # task list reads; add both for this check.
        from app.database import Base
        from app.routes.execution_tasks_v2 import router as execution_router
        Base.metadata.create_all(self.engine)
        self.app.include_router(execution_router)
        tasks = self.client.get(f"/api/v2/projects/{self.project['id']}/tasks")
        self.assertEqual(tasks.status_code, 200, tasks.text)
        row = next(t for t in tasks.json() if t["id"] == str(self.task.id))
        self.assertEqual(row["vendor_names"], ["Electrical Co", "Soon Inactive Co"])
        self.assertEqual(row["vendor_name"], "Electrical Co, Soon Inactive Co")

    def test_every_vendor_on_the_task_hears_about_it_and_no_other_vendor_does(self):
        # Plumbing Co is on the project too (with a reachable contact) but
        # not on this task, so it must hear nothing about it.
        with self.Session.begin() as session:
            session.add(V2VendorContact(vendor_id=self.vendor_plumbing_id, name="Pappu", phone="9000000009", is_primary=True))
        self.client.post(self.url(), json={"vendor_id": str(self.vendor_electrical_id)})
        self.client.post(self.url(), json={"vendor_id": str(self.second_id)})
        with self.Session() as session:
            from app.execution_models import Task
            dispatch = MessageDispatchService(session)
            reminder_phones = sorted(r.phone for r in dispatch._resolve_vendor_recipient_for_task(session.get(Task, self.task.id)))
            assigned = {
                event.payload["vendor_id"]: [r.phone for r in dispatch._resolve_vendor_task_event_recipients(event)]
                for event in session.scalars(select(OutboxEvent).where(OutboxEvent.event_type == "task.vendor_assigned"))
            }
        self.assertEqual(reminder_phones, ["9000000001", "9000000004"])  # Ravi and Sunil, not Pappu
        # Each assignment message goes to its own vendor only.
        self.assertEqual(assigned, {str(self.vendor_electrical_id): ["9000000001"], str(self.second_id): ["9000000004"]})

    def test_swap_the_vendor_in_one_step(self):
        self.client.post(self.url(), json={"vendor_id": str(self.vendor_electrical_id)})
        self.act_as_supervisor()
        response = self.client.post(self.url(), json={"vendor_id": str(self.second_id), "replace": True})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.live(), [self.second_id])
        with self.Session() as session:
            ended = session.scalar(select(V2AuditEvent).where(V2AuditEvent.action == "VENDOR_TASK_UNASSIGNED"))
            self.assertEqual(ended.reason, "Replaced by Soon Inactive Co.")
            notices = session.scalars(select(OutboxEvent).where(OutboxEvent.event_type == "task.vendor_unassigned")).all()
            self.assertEqual([n.payload["vendor_id"] for n in notices], [str(self.vendor_electrical_id)])

    def test_same_vendor_cannot_be_assigned_twice(self):
        self.client.post(self.url(), json={"vendor_id": str(self.vendor_electrical_id)})
        again = self.client.post(self.url(), json={"vendor_id": str(self.vendor_electrical_id)})
        self.assertEqual(again.status_code, 409)
        self.assertIn("already assigned", again.text)

    def test_wrong_trade_is_still_refused(self):
        response = self.client.post(self.url(), json={"vendor_id": str(self.vendor_plumbing_id)})
        self.assertEqual(response.status_code, 422)

    def test_outsider_cannot_assign(self):
        self.act_as(User(id=uuid.uuid4(), name="Outsider", email="o@example.com", role=UserRole.supervisor, active=True))
        self.assertEqual(self.client.post(self.url(), json={"vendor_id": str(self.vendor_electrical_id)}).status_code, 403)


del TaskVendorAssignmentApiTests  # keep the harness's own tests from running twice here
