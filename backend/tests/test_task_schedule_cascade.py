"""The rule for moving the tasks that wait on a rescheduled task
(`app.services.task_schedule_cascade`), on plain data."""

import unittest
import uuid
from datetime import date

from app.services.task_schedule_cascade import Edge, PlannedTask, plan_dependent_shifts

TODAY = date(2026, 12, 1)


def ids(*names):
    return {name: uuid.uuid5(uuid.NAMESPACE_DNS, name) for name in names}


class CascadeTests(unittest.TestCase):
    def setUp(self):
        self.id = ids("doc", "layout", "drawings", "boq", "permit")
        # doc 3-5 Dec -> layout 6-7 -> drawings 8-10; permit 6-9 (independent) -> drawings
        self.tasks = [
            PlannedTask(self.id["doc"], "in_progress", date(2026, 12, 3), date(2026, 12, 5)),
            PlannedTask(self.id["layout"], "planned", date(2026, 12, 6), date(2026, 12, 7)),
            PlannedTask(self.id["drawings"], "planned", date(2026, 12, 8), date(2026, 12, 10)),
            PlannedTask(self.id["permit"], "planned", date(2026, 12, 6), date(2026, 12, 9)),
        ]
        self.edges = [
            Edge(self.id["doc"], self.id["layout"], "finish_to_start"),
            Edge(self.id["layout"], self.id["drawings"], "finish_to_start"),
        ]

    def plan(self, start, end, tasks=None, edges=None, today=TODAY):
        shifts = plan_dependent_shifts(tasks or self.tasks, edges or self.edges, self.id["doc"], start, end, today)
        names = {v: k for k, v in self.id.items()}
        return {names[s.task_id]: (s.to_start, s.to_end) for s in shifts}

    def test_finishing_early_pulls_the_chain_forward_by_the_same_days(self):
        self.assertEqual(self.plan(date(2026, 12, 3), date(2026, 12, 2)), {
            "layout": (date(2026, 12, 3), date(2026, 12, 4)),
            "drawings": (date(2026, 12, 5), date(2026, 12, 7)),
        })

    def test_a_delay_pushes_the_chain_back_and_keeps_lengths(self):
        self.assertEqual(self.plan(date(2026, 12, 3), date(2026, 12, 8)), {
            "layout": (date(2026, 12, 9), date(2026, 12, 10)),
            "drawings": (date(2026, 12, 11), date(2026, 12, 13)),
        })

    def test_another_predecessor_holds_a_task_back(self):
        edges = [*self.edges, Edge(self.id["permit"], self.id["drawings"], "finish_to_start")]
        # Permit still ends on the 9th, so drawings can't start before the 10th.
        self.assertEqual(self.plan(date(2026, 12, 3), date(2026, 12, 2), edges=edges), {
            "layout": (date(2026, 12, 3), date(2026, 12, 4)),
            "drawings": (date(2026, 12, 10), date(2026, 12, 12)),
        })

    def test_never_pulled_before_today(self):
        moved = self.plan(date(2026, 11, 20), date(2026, 11, 22), today=date(2026, 12, 4))
        self.assertEqual(moved["layout"][0], date(2026, 12, 4))

    def test_started_work_keeps_its_plan_and_stops_the_move(self):
        tasks = [t if t.id != self.id["layout"] else PlannedTask(t.id, "in_progress", t.start, t.end) for t in self.tasks]
        self.assertEqual(self.plan(date(2026, 12, 3), date(2026, 12, 8), tasks=tasks), {})

    def test_start_to_start_follows_the_start(self):
        edges = [Edge(self.id["doc"], self.id["permit"], "start_to_start")]
        tasks = [*self.tasks[:3], PlannedTask(self.id["permit"], "planned", date(2026, 12, 4), date(2026, 12, 6))]
        self.assertEqual(self.plan(date(2026, 12, 5), date(2026, 12, 7), tasks=tasks, edges=edges), {
            "permit": (date(2026, 12, 6), date(2026, 12, 8)),
        })

    def test_nothing_moves_when_the_end_does_not(self):
        self.assertEqual(self.plan(date(2026, 12, 2), date(2026, 12, 5)), {})


if __name__ == "__main__":
    unittest.main()
