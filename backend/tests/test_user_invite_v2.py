from __future__ import annotations

import unittest
import uuid
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import current_user
from app.config import settings
from app.database import get_db
from app.execution_models import OutboxEvent
from app.models import EmployeeProfile, User, UserAccountEvent, UserRole
from app.routes.users import router as users_router

ACTOR_ID = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1")


class UserInviteOutboxEmissionTests(unittest.TestCase):
    """U13: `invite_user` emits a `user.created` outbox event (R13) resolving
    to the newly invited user themselves, in the same transaction as the
    roster row and its `EmployeeProfile` - follows the exact
    `OutboxService(db).emit(...)` call shape U1-U3 already established (see
    `activate_project` in `app.routes.projects_v2`)."""

    def setUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        @event.listens_for(self.engine, "connect")
        def attach_schema(dbapi_connection, _connection_record):
            dbapi_connection.execute("ATTACH DATABASE ':memory:' AS siteops_v2")

        for table in (
            User.__table__,
            EmployeeProfile.__table__,
            UserAccountEvent.__table__,
            OutboxEvent.__table__,
        ):
            table.create(self.engine)

        self.Session = sessionmaker(bind=self.engine, expire_on_commit=False)
        with self.Session.begin() as session:
            session.add(User(
                id=ACTOR_ID, name="Admin", email="admin@example.com",
                role=UserRole.super_admin, active=True, supabase_user_id=uuid.uuid4(),
            ))

        app = FastAPI()
        app.include_router(users_router)

        def override_db():
            with self.Session() as session:
                yield session

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[current_user] = lambda: self._actor()
        self.app = app
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        self.engine.dispose()

    def _actor(self) -> User:
        with self.Session() as session:
            return session.get(User, ACTOR_ID)

    def _outbox_events(self) -> list[OutboxEvent]:
        with self.Session() as session:
            return list(session.scalars(select(OutboxEvent)).all())

    def _invite(self, role: UserRole, email: str = "new-employee@example.com", code: str = "EMP100"):
        response = self.client.post("/api/users/invite", json={
            "name": "New Employee",
            "email": email,
            "phone": "+919876543210",
            "role": role.value,
            "employee_code": code,
            "designation": "Site Engineer",
        })
        self.assertEqual(response.status_code, 200, response.text)
        return uuid.UUID(response.json()["id"])

    def test_inviting_a_user_emits_one_welcome_event(self):
        with patch.object(settings, "welcome_whatsapp_enabled", True):
            new_user_id = self._invite(UserRole.internal_employee)

        events = self._outbox_events()
        self.assertEqual(len(events), 1)
        emitted = events[0]
        self.assertEqual(emitted.event_type, "user.created")
        self.assertEqual(emitted.aggregate_type, "user")
        self.assertEqual(emitted.aggregate_id, new_user_id)
        self.assertEqual(emitted.payload, {
            "user_id": str(new_user_id),
            "name": "New Employee",
            "email": "new-employee@example.com",
            "role_label": "Internal Employee",
        })
        self.assertEqual(emitted.status, "pending")

    def test_project_managers_and_supervisors_get_the_welcome_with_a_login_link(self):
        with patch.object(settings, "welcome_whatsapp_enabled", True):
            self._invite(UserRole.project_manager, "pm@example.com", "PM100")
            self._invite(UserRole.supervisor, "sup@example.com", "SUP100")

        events = self._outbox_events()
        self.assertEqual([e.event_type for e in events], ["user.created_with_login"] * 2)
        # The one-time token is minted at send time, never kept in the outbox.
        for emitted in events:
            self.assertNotIn("setup_token", emitted.payload)

    def test_no_welcome_is_emitted_while_welcome_messages_are_switched_off(self):
        with patch.object(settings, "welcome_whatsapp_enabled", False):
            self._invite(UserRole.project_manager)
        self.assertEqual(self._outbox_events(), [])


if __name__ == "__main__":
    unittest.main()
