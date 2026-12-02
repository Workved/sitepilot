"""When a task's planned dates move, work out how the tasks that wait on it
should move too.

Pure planning, no writes: `TaskRescheduleService` uses it both to preview a
change and to apply it, so what the user is shown is exactly what is saved.

The rule, in plain words:
- A task that waits on a moved task moves by the same number of days, so the
  gaps the plan had between them are kept.
- It never moves earlier than its other predecessors allow (finish-to-start:
  the day after they end; start-to-start: the day they start), and never
  earlier than today or the project start - unless it was already planned
  there.
- When it waits on several moved tasks, the one that moved latest decides.
- Only work that has not started moves (planned / ready). A task that is
  already running or finished keeps its plan, and nothing is moved through
  it: what comes after it waits on it, not on the task that was changed.
- Each task keeps its length.
"""

from __future__ import annotations

import uuid
from collections import deque
from dataclasses import dataclass
from datetime import date, timedelta

MOVABLE_STATUSES = {"planned", "ready"}


@dataclass(frozen=True)
class PlannedTask:
    id: uuid.UUID
    status: str
    start: date | None
    end: date | None


@dataclass(frozen=True)
class Edge:
    predecessor: uuid.UUID
    successor: uuid.UUID
    kind: str  # finish_to_start | start_to_start


@dataclass(frozen=True)
class Shift:
    task_id: uuid.UUID
    from_start: date
    from_end: date
    to_start: date
    to_end: date

    @property
    def days(self) -> int:
        return (self.to_start - self.from_start).days


def plan_dependent_shifts(
    tasks: list[PlannedTask],
    edges: list[Edge],
    root_id: uuid.UUID,
    new_start: date,
    new_end: date,
    today: date,
    project_start: date | None = None,
) -> list[Shift]:
    """The dependents of `root_id` that move, in dependency order."""
    by_id = {task.id: task for task in tasks}
    root = by_id.get(root_id)
    if root is None:
        return []
    successors: dict[uuid.UUID, list[Edge]] = {}
    predecessors: dict[uuid.UUID, list[Edge]] = {}
    for edge in edges:
        if edge.predecessor in by_id and edge.successor in by_id:
            successors.setdefault(edge.predecessor, []).append(edge)
            predecessors.setdefault(edge.successor, []).append(edge)

    # Everything downstream of the root, then a topological order over it.
    reachable: set[uuid.UUID] = set()
    queue = deque([root_id])
    while queue:
        for edge in successors.get(queue.popleft(), []):
            if edge.successor not in reachable and edge.successor != root_id:
                reachable.add(edge.successor)
                queue.append(edge.successor)
    indegree = {node: sum(1 for e in predecessors.get(node, []) if e.predecessor in reachable) for node in reachable}
    ready = deque(sorted((n for n, d in indegree.items() if d == 0), key=str))
    order: list[uuid.UUID] = []
    while ready:
        node = ready.popleft()
        order.append(node)
        for edge in successors.get(node, []):
            if edge.successor in indegree:
                indegree[edge.successor] -= 1
                if indegree[edge.successor] == 0:
                    ready.append(edge.successor)
    # A cycle should never exist; if it does, leave those tasks alone.

    dates: dict[uuid.UUID, tuple[date | None, date | None]] = {t.id: (t.start, t.end) for t in tasks}
    dates[root_id] = (new_start, new_end)
    moved: dict[uuid.UUID, tuple[int, int]] = {}  # task -> (start delta, end delta)
    if root.start and root.end:
        moved[root_id] = ((new_start - root.start).days, (new_end - root.end).days)

    shifts: list[Shift] = []
    for node in order:
        task = by_id[node]
        if task.status not in MOVABLE_STATUSES or not task.start or not task.end:
            continue
        deltas = []
        earliest = None
        for edge in predecessors.get(node, []):
            pred_start, pred_end = dates[edge.predecessor]
            if edge.predecessor in moved:
                start_delta, end_delta = moved[edge.predecessor]
                deltas.append(start_delta if edge.kind == "start_to_start" else end_delta)
            bound = pred_start if edge.kind == "start_to_start" else (pred_end + timedelta(days=1) if pred_end else None)
            if bound and (earliest is None or bound > earliest):
                earliest = bound
        if not deltas:
            continue
        delta = max(deltas)
        if delta == 0:
            continue
        to_start = task.start + timedelta(days=delta)
        if earliest and to_start < earliest:
            to_start = earliest
        if delta < 0:
            floor = max(d for d in (today, project_start) if d)
            to_start = max(to_start, min(floor, task.start))
        if to_start == task.start:
            continue
        to_end = to_start + (task.end - task.start)
        dates[node] = (to_start, to_end)
        moved[node] = ((to_start - task.start).days, (to_end - task.end).days)
        shifts.append(Shift(node, task.start, task.end, to_start, to_end))
    return shifts
