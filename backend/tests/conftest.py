"""Shared test setup.

Each test module creates only the tables it needs. Subtasks are read on
every task list and checked on every submit/complete, so wherever a test
database gets the `tasks` table it gets `task_subtasks` alongside it.
"""
from sqlalchemy import event

from app.execution_models import Task, TaskSubtask


@event.listens_for(Task.__table__, "after_create")
def _create_subtasks_with_tasks(_target, connection, **_kw):
    TaskSubtask.__table__.create(connection, checkfirst=True)
