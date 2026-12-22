"""Reminders around material orders (app/services/material_reminders.py),
moving a sent order's date, the vendor's answer to "delivery tomorrow", and
material orders following their task when it is rescheduled.

Builds on the step-3 harness: T001 starts 1 Aug 2026 and its materials make
two drafts (Shree Cement: cement + sand; Tile World: tiles)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

from sqlalchemy import select

from app.config import settings
from app.execution_models import InboundMessage, OutboxEvent
from app.material_models import Material, MaterialOrder
from app.services.inbound_message import InboundMessageService
from app.services.material_reminders import MaterialReminderService
from app.services.message_dispatch import MessageDispatchService
from app.services.message_templates import render_components, resolve_for
from tests import test_task_materials_v2 as step3

CEMENT = step3.CEMENT

IST = timezone(timedelta(hours=5, minutes=30))
CEMENT_PHONE = "+919811000001"
TILE_PHONE = "+919811000002"


def ist(day: int, month: int = 7, hour: int = 10) -> datetime:
    return datetime(2026, month, day, hour, 0, tzinfo=IST)


class MaterialReminderTests(step3.TaskMaterialDraftTests):
    locals().update({name: None for name in dir(step3.TaskMaterialDraftTests) if name.startswith("test_")})

    def setUp(self):
        super().setUp()
        InboundMessage.__table__.create(self.engine, checkfirst=True)
        with self.Session.begin() as session:
            session.get(Material, CEMENT).lead_time_days = 4  # cement needs 4 days' notice

    # ---- helpers -----------------------------------------------------------

    def run_pass(self, now):
        with self.Session() as session:
            return [(name, order.code) for name, order in MaterialReminderService(session).send_due(now)]

    def events(self, event_type):
        with self.Session() as session:
            return session.scalars(select(OutboxEvent).where(OutboxEvent.event_type == event_type).order_by(OutboxEvent.created_at)).all()

    def recipients(self, event):
        with self.Session() as session:
            return MessageDispatchService(session)._resolve_recipients(event)

    def live_drafts(self):
        project = self.activate_project()
        orders = self.drafts(project["id"])["orders"]
        by_vendor = {o["vendor"]["name"]: o for o in orders}
        return project, by_vendor["Shree Cement"], by_vendor["Tile World"]

    def send(self, order):
        self.act_as_supervisor()
        response = self.client.post(f"/api/v2/material-orders/{order['id']}/send")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def vendor_says(self, phone, text, message_id):
        with self.Session() as session:
            return InboundMessageService(session).process(message_id, phone, text)

    def order(self, order_id):
        with self.Session() as session:
            return session.get(MaterialOrder, uuid.UUID(order_id))

    # ---- drafts not sent ---------------------------------------------------

    def test_an_unsent_draft_is_reminded_once_its_longest_lead_time_is_reached(self):
        _, cement, tiles = self.live_drafts()
        # Cement needs 4 days: due on 27 Jul (1 Aug - 4 - 1). Tiles need 1: 30 Jul.
        self.assertEqual(self.run_pass(ist(26)), [])
        self.assertEqual(self.run_pass(ist(27, hour=15)), [])  # after the 1 PM window
        self.assertEqual(self.run_pass(ist(27)), [("draft_due", cement["code"])])
        self.assertEqual(self.run_pass(ist(27, hour=11)), [])  # once only
        self.assertIn(("draft_due", tiles["code"]), self.run_pass(ist(30)))

        event = self.events("material_order.draft_due")[0]
        self.assertEqual(
            {k: event.payload[k] for k in ("order_label", "vendor_label", "lead_days", "task_start_label", "item_count")},
            {"order_label": cement["code"], "vendor_label": "Shree Cement", "lead_days": "4", "task_start_label": "01 Aug 2026", "item_count": "2"},
        )
        self.assertTrue(event.payload["task_label"].startswith("T001 "))
        recipients = self.recipients(event)
        self.assertEqual(len(recipients), 2)  # the project's PM and Supervisor
        self.assertTrue(all(r.employee_id for r in recipients))

    def test_a_sent_draft_is_never_reminded(self):
        _, cement, _ = self.live_drafts()
        self.send(cement)
        self.assertNotIn(("draft_due", cement["code"]), self.run_pass(ist(27)))

    def test_nothing_is_claimed_while_whatsapp_is_off(self):
        _, cement, _ = self.live_drafts()
        with patch.object(settings, "material_order_whatsapp_enabled", False):
            self.assertEqual(self.run_pass(ist(27)), [])
        # Switched on later, the reminder still goes.
        self.assertEqual(self.run_pass(ist(27)), [("draft_due", cement["code"])])

    # ---- delivery tomorrow -------------------------------------------------

    def test_vendor_is_reminded_the_day_before_and_will_deliver_accepts_the_order(self):
        _, cement, _ = self.live_drafts()
        sent = self.send(cement)
        self.assertNotIn(("delivery_reminder", sent["code"]), self.run_pass(ist(30)))
        self.assertIn(("delivery_reminder", sent["code"]), self.run_pass(ist(31)))
        self.assertNotIn(("delivery_reminder", sent["code"]), self.run_pass(ist(31, hour=12)))

        event = self.events("material_order.delivery_reminder")[0]
        self.assertEqual([r.phone for r in self.recipients(event)], [CEMENT_PHONE])
        spec = resolve_for("material_order.delivery_reminder", "vendor")
        buttons = [c["parameters"][0]["payload"] for c in render_components(spec, {**event.payload, "project_name": "P"}) if c.get("sub_type") == "quick_reply"]
        self.assertEqual(buttons, [f"ORDERCONFIRM {sent['code']}", f"ORDERDELAY {sent['code']}"])
        with patch.object(settings, "whatsapp_templates_v2", True):
            self.assertEqual(spec.meta_template_name, "material_delivery_tomorrow_1")
            self.assertIsNone(resolve_for("material_order.delivery_reminder", "staff"))

        result = self.vendor_says(CEMENT_PHONE, f"ORDERCONFIRM {sent['code']}", "wamid-c1")
        self.assertEqual(result.processing_status, "processed")
        order = self.order(sent["id"])
        self.assertEqual((order.status, order.delivery_reply), ("accepted", "confirmed"))
        self.assertEqual(len(self.events("vendor_reply.order_delivery_confirmed")), 1)

    def test_cant_deliver_tells_the_team(self):
        _, _, tiles = self.live_drafts()
        sent = self.send(tiles)
        result = self.vendor_says(TILE_PHONE, f"ORDERDELAY {sent['code']} truck broke down", "wamid-d1")
        self.assertEqual(result.processing_status, "processed")
        self.assertEqual(self.order(sent["id"]).delivery_reply, "delayed")
        notice = self.events("material_order.vendor_responded")[-1]
        self.assertEqual((notice.payload["response_label"], notice.payload["note"]), ("Can't deliver on time", "truck broke down"))
        self.assertEqual(len(self.recipients(notice)), 2)
        # Another vendor can't answer for it.
        self.assertEqual(self.vendor_says(CEMENT_PHONE, f"ORDERDELAY {sent['code']}", "wamid-d2").processing_status, "rejected")

    # ---- not arrived -------------------------------------------------------

    def test_team_is_asked_once_if_nothing_arrived(self):
        _, cement, tiles = self.live_drafts()
        sent = self.send(cement)
        delivered = self.send(tiles)
        with self.Session.begin() as session:
            session.get(MaterialOrder, uuid.UUID(delivered["id"])).status = "delivered"
        self.assertNotIn(("delivery_overdue", sent["code"]), self.run_pass(ist(1, month=8)))
        checks = [c for c in self.run_pass(ist(2, month=8)) if c[0] == "delivery_overdue"]
        self.assertEqual(checks, [("delivery_overdue", sent["code"])])
        self.assertEqual([c for c in self.run_pass(ist(3, month=8)) if c[0] == "delivery_overdue"], [])
        self.assertEqual(len(self.recipients(self.events("material_order.delivery_overdue")[0])), 2)

    # ---- moving the delivery date -------------------------------------------

    def test_moving_a_sent_orders_date_asks_the_vendor_to_accept_again(self):
        _, cement, _ = self.live_drafts()
        sent = self.send(cement)
        self.vendor_says(CEMENT_PHONE, f"ORDERACCEPT {sent['code']}", "wamid-a1")
        self.run_pass(ist(31))  # delivery reminder queued for 1 Aug
        self.assertEqual(self.client.patch(f"/api/v2/material-orders/{sent['id']}/delivery-date", json={"delivery_date": "2026-07-01"}).status_code, 422)

        response = self.client.patch(f"/api/v2/material-orders/{sent['id']}/delivery-date", json={"delivery_date": "2026-08-04", "reason": "Slab late"})
        self.assertEqual(response.status_code, 200, response.text)
        moved = response.json()
        self.assertEqual((moved["status"], moved["delivery_date"], moved["delivery_reply"]), ("sent", "2026-08-04", None))
        event = self.events("material_order.changed")[0]
        self.assertEqual((event.payload["change_label"], event.payload["before_label"], event.payload["after_label"]),
                         ("Delivery date", "01 Aug 2026", "04 Aug 2026"))
        self.assertEqual([r.phone for r in self.recipients(event)], [CEMENT_PHONE])
        # The new date gets its own day-before reminder.
        self.assertIsNone(self.order(sent["id"]).delivery_reminded_at)
        self.assertIn(("delivery_reminder", sent["code"]), self.run_pass(ist(3, month=8)))
        # The vendor accepts the new date with the same button.
        self.assertEqual(self.vendor_says(CEMENT_PHONE, f"ORDERACCEPT {sent['code']}", "wamid-a2").processing_status, "processed")

    def test_only_sent_orders_can_move(self):
        _, cement, _ = self.live_drafts()
        self.act_as_supervisor()
        self.assertEqual(self.client.patch(f"/api/v2/material-orders/{cement['id']}/delivery-date", json={"delivery_date": "2026-08-04"}).status_code, 409)
        sent = self.send(cement)
        self.act_as_outsider()
        self.assertIn(self.client.patch(f"/api/v2/material-orders/{sent['id']}/delivery-date", json={"delivery_date": "2026-08-04"}).status_code, (403, 404))

    # ---- the task moves ---------------------------------------------------

    def test_when_the_task_moves_drafts_follow_and_sent_orders_ask_the_team(self):
        project, cement, tiles = self.live_drafts()
        sent = self.send(tiles)
        task = self.task_t001(project["id"])
        shift = timedelta(days=4)
        self.act_as_supervisor()
        response = self.reschedule(project["id"], task.id, task.planned_start_date + shift, task.planned_end_date + shift)
        self.assertEqual(response.status_code, 200, response.text)

        self.assertEqual(self.order(cement["id"]).delivery_date, date(2026, 8, 5))  # the draft moved, quietly
        self.assertEqual(self.order(sent["id"]).delivery_date, date(2026, 8, 1))    # the sent order did not
        moved = self.events("material_order.task_moved")
        self.assertEqual([e.payload["order_ref"] for e in moved], [sent["code"]])
        self.assertEqual((moved[0].payload["task_start_label"], moved[0].payload["delivery_date_label"]), ("05 Aug 2026", "01 Aug 2026"))
        self.assertEqual(len(self.recipients(moved[0])), 2)
        self.assertEqual(self.events("material_order.changed"), [])  # the vendor hears nothing yet
