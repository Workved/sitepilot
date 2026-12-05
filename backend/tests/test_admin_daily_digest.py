"""The 5 PM IST urgent digest for Admins and Super Admins
(app/services/admin_daily_digest.py)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest import mock

from app.execution_models import EscalationTracking, ProjectExternalApproval, TaskDelayEvent
from app.project_models import V2ProjectExternalGate
from app.services.admin_daily_digest import AdminDailyDigestService
from tests.test_task_reminders import IST, TODAY, ReminderHarness, ist

DIGEST = "admin.daily_urgent_digest"


class AdminDailyDigestTests(ReminderHarness):
    def setUp(self):
        super().setUp()
        EscalationTracking.__table__.create(self.engine)
        patcher = mock.patch("app.services.admin_daily_digest.settings.admin_daily_digest_enabled", True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_digest(self, when: datetime) -> list[str]:
        return [project.code for project in AdminDailyDigestService(self.session).send_due(when)]

    def payload(self, project) -> dict:
        (event,) = [e for e in self.events(DIGEST) if e.aggregate_id == project.id]
        return event.payload

    def _gate_approval(self, project, *, status="assigned", due_at=None) -> ProjectExternalApproval:
        with self.session.begin():
            gate = V2ProjectExternalGate(
                project_id=project.id, original_code=f"E{status}", template_sequence=1, approval_name="Fire NOC",
                mapping_classification="exact", applicability_state="applicable", blocking=True,
                accountable_pm_user_id=self.pm[0].id, source_type="project_manual",
            )
            self.session.add(gate)
            self.session.flush()
            approval = ProjectExternalApproval(
                project_id=project.id, project_gate_id=gate.id, status=status, due_at=due_at,
                assigned_to_user_id=self.employee[0].id if status != "unassigned" else None,
                assigned_by=self.pm[0].id if status != "unassigned" else None,
            )
            self.session.add(approval)
            self.session.flush()
        return approval

    def test_sent_at_5_pm_ist_and_not_before(self):
        self.make_task("D1", status="in_progress", end=TODAY - timedelta(days=2))
        self.assertEqual(self.run_digest(ist(16, 59)), [])
        # 11:30 UTC is 17:00 IST.
        self.assertEqual(self.run_digest(datetime(2026, 9, 28, 11, 30, tzinfo=timezone.utc)), ["PRJ-A"])

    def test_not_sent_late_at_night(self):
        self.make_task("D1", status="in_progress", end=TODAY - timedelta(days=2))
        self.assertEqual(self.run_digest(ist(21, 0)), [])

    def test_once_per_project_per_day(self):
        self.make_task("D1", status="in_progress", end=TODAY - timedelta(days=2))
        self.assertEqual(self.run_digest(ist(17, 0)), ["PRJ-A"])
        self.assertEqual(self.run_digest(ist(17, 5)), [])
        self.assertEqual(self.run_digest(ist(17, 0, day=TODAY + timedelta(days=1))), ["PRJ-A"])

    def test_a_project_with_nothing_urgent_sends_nothing(self):
        self.make_task("OK1", status="in_progress", end=TODAY)  # due today: not late yet
        self.make_task("OK2", status="completed", end=TODAY - timedelta(days=5))
        self.make_task("OK3", status="cancelled", end=TODAY - timedelta(days=5))
        self.make_task("OK4", status="planned", end=TODAY - timedelta(days=5), task_kind="milestone")
        self.assertEqual(self.run_digest(ist(17, 0)), [])

    def test_off_by_default(self):
        self.make_task("D1", status="in_progress", end=TODAY - timedelta(days=2))
        with mock.patch("app.services.admin_daily_digest.settings.admin_daily_digest_enabled", False):
            self.assertEqual(self.run_digest(ist(17, 0)), [])

    def test_counts_delayed_tasks_and_names_the_most_delayed(self):
        self.make_task("D1", status="in_progress", end=TODAY - timedelta(days=2))
        self.make_task("D2", status="planned", end=TODAY - timedelta(days=6))
        self.make_task("D3", status="submitted", end=TODAY - timedelta(days=1))
        self.run_digest(ist(17, 0))
        payload = self.payload(self.project)
        self.assertEqual(payload["delayed_tasks"], "3")
        self.assertEqual(payload["most_delayed"], "D2 Task D2 - 6 days late")
        self.assertEqual(payload["project_name"], "PRJ-A")
        self.assertEqual(payload["project_code"], "PRJ-A")
        self.assertEqual(payload["digest_date"], "28 Sep 2026")

    def test_counts_delays_reported_today_only(self):
        task = self.make_task("R1", status="in_progress", end=TODAY + timedelta(days=3))
        with self.session.begin():
            for created in (ist(10, 0), ist(10, 0, day=TODAY - timedelta(days=1))):
                self.session.add(TaskDelayEvent(
                    task_id=task.id, project_id=self.project.id, responsibility_type="client", reason="Late",
                    impact_days=2, recorded_by=self.supervisor[0].id, created_at=created.astimezone(timezone.utc),
                ))
        self.run_digest(ist(17, 0))
        payload = self.payload(self.project)
        self.assertEqual(payload["delays_reported_today"], "1")
        self.assertEqual(payload["delayed_tasks"], "0")
        self.assertEqual(payload["most_delayed"], "None")

    def test_counts_overdue_undecided_approvals(self):
        self._gate_approval(self.project, status="assigned", due_at=TODAY - timedelta(days=1))
        self._gate_approval(self.project, status="unassigned", due_at=TODAY - timedelta(days=3))
        self._gate_approval(self.project, status="submitted", due_at=TODAY)  # due today: not overdue
        self.run_digest(ist(17, 0))
        self.assertEqual(self.payload(self.project)["overdue_approvals"], "2")

    def test_counts_open_escalations_of_unfinished_work_only(self):
        late = self.make_task("E1", status="in_progress", end=TODAY + timedelta(days=1))
        done = self.make_task("E2", status="completed", end=TODAY + timedelta(days=1))
        approval = self._gate_approval(self.project, status="assigned", due_at=TODAY + timedelta(days=1))
        with self.session.begin():
            for entity_type, entity_id in (("task", late.id), ("task", done.id), ("project_external_approval", approval.id)):
                self.session.add(EscalationTracking(entity_type=entity_type, entity_id=entity_id, stage="admin_escalation"))
            self.session.add(EscalationTracking(entity_type="task", entity_id=late.id, stage="followup"))
        self.run_digest(ist(17, 0))
        self.assertEqual(self.payload(self.project)["escalations"], "2")

    def test_one_digest_per_urgent_project(self):
        # Who receives it (Admins only) is covered in test_message_delivery_dispatch_v2.
        self.make_task("D1", status="in_progress", end=TODAY - timedelta(days=2))
        self.make_task("D2", status="in_progress", end=TODAY - timedelta(days=1), project=self.other_project)
        self.assertEqual(sorted(self.run_digest(ist(17, 0))), ["PRJ-A", "PRJ-B"])
        self.assertEqual(len(self.events(DIGEST)), 2)

    def test_the_daily_pass_runs_the_digest(self):
        from app.services import daily_task_prompts_scheduler

        self.make_task("D1", status="in_progress", end=TODAY - timedelta(days=2))
        with mock.patch.object(daily_task_prompts_scheduler, "SessionLocal", return_value=self.session), \
                mock.patch.object(daily_task_prompts_scheduler, "datetime") as clock:
            clock.now.return_value = ist(17, 0).astimezone(IST)
            daily_task_prompts_scheduler.run_daily_task_prompts_pass()
        self.assertEqual([e.aggregate_id for e in self.events(DIGEST)], [self.project.id])
