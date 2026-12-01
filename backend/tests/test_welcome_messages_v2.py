"""WhatsApp welcome messages: staff (with a one-time set-password link for
Project Managers and Supervisors) and vendor contacts."""

from __future__ import annotations

import hashlib
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.routes.account_setup as account_setup_routes
from app.account_setup_models import AccountSetupToken
from app.auth import current_user
from app.config import settings
from app.database import get_db
from app.execution_models import MessageDelivery, OutboxEvent
from app.models import EmployeeProfile, User, UserAccountEvent, UserRole
from app.routes.account_setup import router as account_setup_router
from app.routes.communication import router as communication_router
from app.routes.vendors import router as vendors_router
from app.services import message_dispatch as message_dispatch_module
from app.services.account_setup import mint_token
from app.services.message_dispatch import MessageDispatchService
from app.vendor_models import V2Vendor, V2VendorContact


@compiles(JSONB, "sqlite")
def compile_jsonb_sqlite(_type, _compiler, **_kw):
    return "JSON"


ADMIN_ID = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1")
PM_ID = uuid.UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb2")


class _CapturingAdapter:
    def __init__(self):
        self.sent: list[tuple[str, str, dict]] = []

    def send(self, recipient_phone, template, payload):
        self.sent.append((recipient_phone, template, payload))
        return message_dispatch_module.ProviderSendResult(ok=True, provider_message_id=f"wamid-{len(self.sent)}")


class WelcomeMessageTests(unittest.TestCase):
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
            MessageDelivery.__table__,
            V2Vendor.__table__,
            V2VendorContact.__table__,
            AccountSetupToken.__table__,
        ):
            table.create(self.engine)

        self.Session = sessionmaker(bind=self.engine, expire_on_commit=False)
        with self.Session.begin() as session:
            session.add_all([
                User(id=ADMIN_ID, name="Admin", email="admin@example.com", role=UserRole.admin, active=True),
                User(id=PM_ID, name="Priya", email="priya@example.com", phone="+919000000010",
                     role=UserRole.project_manager, active=True),
            ])
            session.flush()
            session.add(EmployeeProfile(user_id=PM_ID, employee_code="PM-1", designation="PM"))

        app = FastAPI()
        app.include_router(account_setup_router)
        app.include_router(vendors_router)
        app.include_router(communication_router)

        def override_db():
            with self.Session() as session:
                yield session

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[current_user] = lambda: self._get(User, ADMIN_ID)
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        self.engine.dispose()

    def _get(self, model, key):
        with self.Session() as session:
            return session.get(model, key)

    def _all(self, model):
        with self.Session() as session:
            return list(session.scalars(select(model)).all())

    def _emit(self, event_type, aggregate_type, aggregate_id, payload):
        with self.Session.begin() as session:
            session.add(OutboxEvent(
                event_type=event_type, aggregate_type=aggregate_type, aggregate_id=aggregate_id,
                payload=payload, idempotency_key=f"test:{uuid.uuid4()}", status="pending",
            ))

    def _dispatch(self) -> _CapturingAdapter:
        adapter = _CapturingAdapter()
        with self.Session() as session:
            MessageDispatchService(session, adapter=adapter).process_pending()
        return adapter

    def _mint(self) -> str:
        with self.Session.begin() as session:
            return mint_token(session, PM_ID)

    # ---- staff welcome with login link --------------------------------

    def test_login_welcome_carries_a_one_time_token_stored_only_as_a_hash(self):
        self._emit("user.created_with_login", "user", PM_ID, {
            "user_id": str(PM_ID), "name": "Priya", "email": "priya@example.com", "role_label": "Project Manager",
        })
        adapter = self._dispatch()

        self.assertEqual(len(adapter.sent), 1)
        phone, template, payload = adapter.sent[0]
        self.assertEqual((phone, template), ("+919000000010", "siteops_welcome_login"))
        body, button = payload["components"]
        self.assertEqual([p["text"] for p in body["parameters"]], ["Priya", "Project Manager", "priya@example.com"])
        self.assertEqual((button["type"], button["sub_type"], button["index"]), ("button", "url", "0"))
        token = button["parameters"][0]["text"]

        rows = self._all(AccountSetupToken)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].token_hash, hashlib.sha256(token.encode()).hexdigest())
        self.assertNotIn(token, str(self._all(OutboxEvent)[0].payload))

    def test_a_new_token_revokes_the_previous_unused_one(self):
        first = self._mint()
        second = self._mint()
        self.assertEqual(self.client.post("/api/account-setup/lookup", json={"token": first}).status_code, 404)
        self.assertEqual(self.client.post("/api/account-setup/lookup", json={"token": second}).status_code, 200)

    def test_plain_staff_welcome_has_no_button_and_mints_nothing(self):
        self._emit("user.created", "user", PM_ID, {
            "user_id": str(PM_ID), "name": "Priya", "email": "priya@example.com", "role_label": "Admin",
        })
        adapter = self._dispatch()
        self.assertEqual(adapter.sent[0][1], "siteops_welcome_staff")
        self.assertEqual([c["type"] for c in adapter.sent[0][2]["components"]], ["body"])
        self.assertEqual(self._all(AccountSetupToken), [])

    # ---- set-password page ---------------------------------------------

    def test_lookup_returns_who_the_link_is_for(self):
        response = self.client.post("/api/account-setup/lookup", json={"token": self._mint()})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {"name": "Priya", "email": "priya@example.com"})

    def test_unknown_expired_and_offboarded_links_are_refused_alike(self):
        self.assertEqual(self.client.post("/api/account-setup/lookup", json={"token": "nope"}).status_code, 404)

        expired = self._mint()
        with self.Session.begin() as session:
            session.scalars(select(AccountSetupToken)).one().expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        self.assertEqual(self.client.post("/api/account-setup/lookup", json={"token": expired}).status_code, 404)

        offboarded = self._mint()
        with self.Session.begin() as session:
            session.get(User, PM_ID).active = False
        self.assertEqual(self.client.post("/api/account-setup/lookup", json={"token": offboarded}).status_code, 404)

    def test_completing_sets_the_password_once(self):
        token = self._mint()
        calls = []

        def fake_set_login_password(db, target, password):
            calls.append((target.id, password))
            return None

        with patch.object(account_setup_routes, "set_login_password", fake_set_login_password):
            short = self.client.post("/api/account-setup/complete", json={"token": token, "password": "short"})
            self.assertEqual(short.status_code, 422)

            done = self.client.post("/api/account-setup/complete", json={"token": token, "password": "a-good-password"})
            self.assertEqual(done.status_code, 200, done.text)
            self.assertEqual(done.json(), {"email": "priya@example.com"})

            again = self.client.post("/api/account-setup/complete", json={"token": token, "password": "another-password"})
            self.assertEqual(again.status_code, 404)

        self.assertEqual(calls, [(PM_ID, "a-good-password")])
        events = [e for e in self._all(UserAccountEvent) if e.event_type == "PASSWORD_SET"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].actor_id, PM_ID)

    # ---- vendors -------------------------------------------------------

    def _create_vendor(self, **overrides):
        body = {"name": "Electrical Co", "category": "x", "contact_person": "Ravi", "phone": "+919000000030"}
        body.update(overrides)
        response = self.client.post("/api/vendors", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        return uuid.UUID(response.json()["id"])

    def test_a_new_vendor_gets_its_contact_person_as_primary_contact_and_a_welcome(self):
        with patch.object(settings, "welcome_whatsapp_enabled", True):
            vendor_id = self._create_vendor()

        contacts = self._all(V2VendorContact)
        self.assertEqual(len(contacts), 1)
        self.assertEqual((contacts[0].vendor_id, contacts[0].name, contacts[0].is_primary), (vendor_id, "Ravi", True))

        adapter = self._dispatch()
        self.assertEqual(len(adapter.sent), 1)
        phone, template, payload = adapter.sent[0]
        self.assertEqual((phone, template), (contacts[0].phone, "siteops_welcome_vendor"))
        self.assertEqual([p["text"] for p in payload["components"][0]["parameters"]], ["Ravi", "Electrical Co"])

    def test_adding_a_contact_in_communication_hub_welcomes_that_contact_only(self):
        vendor_id = self._create_vendor()  # switched off: no welcome for the primary
        with patch.object(settings, "welcome_whatsapp_enabled", True):
            response = self.client.post("/api/communication-hub/contacts", json={
                "vendor_id": str(vendor_id), "name": "Sunil", "phone": "+919000000041",
            })
        self.assertEqual(response.status_code, 200, response.text)

        adapter = self._dispatch()
        self.assertEqual(len(adapter.sent), 1)
        self.assertEqual(adapter.sent[0][2]["components"][0]["parameters"][0]["text"], "Sunil")

    def test_a_blacklisted_vendors_contact_is_not_welcomed(self):
        with patch.object(settings, "welcome_whatsapp_enabled", True):
            vendor_id = self._create_vendor()
        with self.Session.begin() as session:
            session.get(V2Vendor, vendor_id).status = "blacklisted"
        self.assertEqual(self._dispatch().sent, [])

    def test_editing_a_vendor_updates_its_primary_contact_while_they_still_match(self):
        vendor_id = self._create_vendor()
        body = {"name": "Electrical Co", "category": "x", "contact_person": "Ravi Kumar", "phone": "+919000000031"}
        self.assertEqual(self.client.put(f"/api/vendors/{vendor_id}", json=body).status_code, 200)
        contact = self._all(V2VendorContact)[0]
        self.assertEqual((contact.name, contact.phone), ("Ravi Kumar", self._get(V2Vendor, vendor_id).phone))

        # Once someone changes the contact itself, vendor edits leave it be.
        with self.Session.begin() as session:
            session.get(V2VendorContact, contact.id).phone = "+919000000099"
        body["contact_person"] = "Someone Else"
        self.assertEqual(self.client.put(f"/api/vendors/{vendor_id}", json=body).status_code, 200)
        contact = self._all(V2VendorContact)[0]
        self.assertEqual((contact.name, contact.phone), ("Ravi Kumar", "+919000000099"))


if __name__ == "__main__":
    unittest.main()
