"""Materials on template tasks become draft orders when a project goes live,
and the project's PM / Supervisor checks and sends (or discards) them.

Reuses the running-project harness of `test_task_reschedule_v2`
(T001 day 1, T002, T003; Admin / PM / Supervisor / outsider)."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import select

from app.config import settings
from app.material_models import Material, MaterialImage, MaterialOrder, MaterialOrderFile, MaterialOrderItem, MaterialVendor
from app.execution_models import OutboxEvent
from app.routes.materials_v2 import router as materials_router
from app.services.materials import clean_task_materials
from app.template_models import V2TemplateTask
from app.vendor_models import V2Vendor, V2VendorContact
from tests.test_task_reschedule_v2 import TaskRescheduleApiTests

CEMENT_CO = uuid.UUID("7a000000-0000-4000-8000-0000000000a1")
TILE_CO = uuid.UUID("7a000000-0000-4000-8000-0000000000a2")
LABOUR_CO = uuid.UUID("7a000000-0000-4000-8000-0000000000a3")
CEMENT = uuid.UUID("7b000000-0000-4000-8000-0000000000b1")
SAND = uuid.UUID("7b000000-0000-4000-8000-0000000000b2")
TILE = uuid.UUID("7b000000-0000-4000-8000-0000000000b3")
GLUE = uuid.UUID("7b000000-0000-4000-8000-0000000000b4")
TODAY = date(2026, 7, 25)  # before the project's 1 Aug start


class TaskMaterialDraftTests(TaskRescheduleApiTests):
    locals().update({name: None for name in dir(TaskRescheduleApiTests) if name.startswith("test_")})

    def setUp(self):
        super().setUp()
        for table in (V2Vendor.__table__, V2VendorContact.__table__, Material.__table__, MaterialVendor.__table__, MaterialImage.__table__,
                      MaterialOrder.__table__, MaterialOrderItem.__table__, MaterialOrderFile.__table__):
            table.create(self.engine, checkfirst=True)
        self.app.include_router(materials_router)
        for item in (patch("app.services.materials.ist_today", return_value=TODAY), patch.object(settings, "material_order_whatsapp_enabled", True)):
            item.start()
            self.addCleanup(item.stop)
        with self.Session.begin() as session:
            for vendor_id, name, sells in ((CEMENT_CO, "Shree Cement", True), (TILE_CO, "Tile World", True), (LABOUR_CO, "Ravi Civil", False)):
                session.add(V2Vendor(id=vendor_id, name=name, contact_person="Owner", phone="+919800000000", sells_material=sells, status="active"))
            session.flush()
            for vendor_id in (CEMENT_CO, TILE_CO):
                session.add(V2VendorContact(vendor_id=vendor_id, name="Mukesh", phone="+91981100000" + str(vendor_id)[-1], is_primary=True))
            for material_id, name, unit in ((CEMENT, "Cement", "bag"), (SAND, "Sand", "brass"), (TILE, "Floor tile", "box"), (GLUE, "Tile glue", "bag")):
                session.add(Material(id=material_id, name=name, unit=unit, lead_time_days=1))
            session.flush()
            session.add(MaterialVendor(material_id=SAND, vendor_id=CEMENT_CO, position=0))
            tasks = {t.code: t for t in session.scalars(select(V2TemplateTask))}
            # T001: cement from a named vendor, sand from its usual vendor, tiles from Tile World.
            tasks["T001"].materials = [
                {"material_id": str(CEMENT), "quantity": "50", "vendor_id": str(CEMENT_CO)},
                {"material_id": str(SAND), "quantity": "2", "vendor_id": None},
                {"material_id": str(TILE), "quantity": "40", "vendor_id": str(TILE_CO)},
            ]
            # T002: glue has no vendor anywhere -> a draft without a vendor.
            tasks["T002"].materials = [{"material_id": str(GLUE), "quantity": "10", "vendor_id": None}]

    def drafts(self, project_id):
        response = self.client.get(f"/api/v2/material-orders?project_id={project_id}&status=drafts")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def placed_events(self):
        with self.Session() as session:
            return session.scalars(select(OutboxEvent).where(OutboxEvent.event_type == "material_order.placed")).all()

    def test_going_live_makes_one_draft_per_task_and_vendor(self):
        project = self.activate_project()
        data = self.drafts(project["id"])
        self.assertEqual(data["draft_count"], 3)
        summary = sorted((o["task"]["code"], o["vendor"]["name"], o["delivery_date"], [(i["material_name"], i["quantity"]) for i in o["items"]]) for o in data["orders"])
        self.assertEqual(summary, [
            ("T001", "Shree Cement", "2026-08-01", [("Cement", "50"), ("Sand", "2")]),
            ("T001", "Tile World", "2026-08-01", [("Floor tile", "40")]),
            ("T002", "", summary[2][2], [("Tile glue", "10")]),
        ])
        self.assertTrue(all(o["status"] == "draft" and o["can_edit_draft"] and not o["can_cancel"] for o in data["orders"]))
        # Nobody is messaged about a draft, and it isn't an "open" order yet.
        self.assertEqual(self.placed_events(), [])
        self.assertEqual(self.client.get(f"/api/v2/material-orders?project_id={project['id']}&status=open").json()["orders"], [])

    def test_supervisor_checks_and_sends_a_draft(self):
        project = self.activate_project()
        order = next(o for o in self.drafts(project["id"])["orders"] if o["vendor"]["name"] == "Shree Cement")
        cement, sand = order["items"]
        self.act_as_supervisor()
        response = self.client.patch(f"/api/v2/material-orders/{order['id']}/draft", json={
            "delivery_date": "2026-07-31", "notes": "Gate 2", "items": [{"item_id": cement["id"], "quantity": 60}, {"item_id": sand["id"], "quantity": 0}],
        })
        self.assertEqual(response.status_code, 200, response.text)
        changed = response.json()
        self.assertEqual([(i["material_name"], i["quantity"]) for i in changed["items"]], [("Cement", "60")])
        self.assertEqual((changed["delivery_date"], changed["notes"]), ("2026-07-31", "Gate 2"))

        response = self.client.post(f"/api/v2/material-orders/{order['id']}/send")
        self.assertEqual(response.status_code, 200, response.text)
        sent = response.json()
        self.assertEqual(sent["status"], "sent")
        self.assertEqual(sent["placed_by_name"], "Supervisor")
        self.assertTrue(sent["can_record_response"])
        self.assertEqual([e.payload["order_ref"] for e in self.placed_events()], [sent["code"]])
        # Once sent it is an ordinary order: no more draft changes.
        self.assertEqual(self.client.post(f"/api/v2/material-orders/{order['id']}/send").status_code, 409)
        self.assertEqual(self.client.patch(f"/api/v2/material-orders/{order['id']}/draft", json={"notes": "x"}).status_code, 409)

    def test_a_draft_needs_a_vendor_that_sells_material_and_a_future_date(self):
        project = self.activate_project()
        glue = next(o for o in self.drafts(project["id"])["orders"] if not o["vendor"]["name"])
        self.assertEqual(self.client.post(f"/api/v2/material-orders/{glue['id']}/send").status_code, 422)
        self.assertEqual(self.client.patch(f"/api/v2/material-orders/{glue['id']}/draft", json={"vendor_id": str(LABOUR_CO)}).status_code, 422)
        self.assertEqual(self.client.patch(f"/api/v2/material-orders/{glue['id']}/draft", json={"delivery_date": "2026-07-01"}).status_code, 422)
        self.assertEqual(self.client.patch(f"/api/v2/material-orders/{glue['id']}/draft", json={"items": [{"item_id": glue["items"][0]["id"], "quantity": 0}]}).status_code, 422)
        self.assertEqual(self.client.patch(f"/api/v2/material-orders/{glue['id']}/draft", json={"vendor_id": str(TILE_CO)}).status_code, 200)
        self.assertEqual(self.client.post(f"/api/v2/material-orders/{glue['id']}/send").json()["vendor"]["name"], "Tile World")

    def test_discarding_a_draft_tells_nobody(self):
        project = self.activate_project()
        order = self.drafts(project["id"])["orders"][0]
        self.act_as_pm()
        response = self.client.post(f"/api/v2/material-orders/{order['id']}/discard")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "cancelled")
        self.assertEqual(self.drafts(project["id"])["draft_count"], 2)
        with self.Session() as session:
            self.assertEqual(session.scalars(select(OutboxEvent).where(OutboxEvent.event_type.like("material_order.%"))).all(), [])

    def test_only_the_project_team_handles_drafts(self):
        project = self.activate_project()
        order = self.drafts(project["id"])["orders"][0]
        self.act_as_outsider()
        self.assertEqual(self.client.post(f"/api/v2/material-orders/{order['id']}/send").status_code, 404)
        self.assertEqual(self.drafts(project["id"])["draft_count"], 0)

    def test_templates_without_materials_make_no_drafts(self):
        with self.Session.begin() as session:
            for task in session.scalars(select(V2TemplateTask)):
                task.materials = []
        project = self.activate_project()
        self.assertEqual(self.drafts(project["id"])["orders"], [])

    def test_task_materials_are_checked_when_the_template_is_edited(self):
        with self.Session() as session:
            cleaned = clean_task_materials(session, [{"material_id": CEMENT, "quantity": Decimal("12.50"), "vendor_id": CEMENT_CO}, {"material_id": SAND, "quantity": 1, "vendor_id": None}])
            self.assertEqual(cleaned, [{"material_id": str(CEMENT), "quantity": "12.5", "vendor_id": str(CEMENT_CO)},
                                       {"material_id": str(SAND), "quantity": "1", "vendor_id": None}])
            bad = (
                [{"material_id": CEMENT, "quantity": 1}, {"material_id": CEMENT, "quantity": 2}],   # twice
                [{"material_id": CEMENT, "quantity": 1, "vendor_id": LABOUR_CO}],                  # doesn't sell material
                [{"material_id": uuid.uuid4(), "quantity": 1}],                                    # not in the directory
            )
            for lines in bad:
                with self.assertRaises(HTTPException):
                    clean_task_materials(session, lines)
            session.get(Material, CEMENT).active = False
            with self.assertRaises(HTTPException):
                clean_task_materials(session, [{"material_id": CEMENT, "quantity": 1}])
            # ...unless the task already had it, so hiding never blocks other edits.
            kept = [{"material_id": str(CEMENT), "quantity": "1", "vendor_id": None}]
            self.assertEqual(len(clean_task_materials(session, [{"material_id": CEMENT, "quantity": 1}], keep=kept)), 1)

    def test_task_materials_with_sizes_need_one_and_drafts_keep_it(self):
        with self.Session.begin() as session:
            session.get(Material, TILE).variants = ["600 x 600 mm", "800 x 800 mm"]
        with self.Session() as session:
            with self.assertRaises(HTTPException):
                clean_task_materials(session, [{"material_id": TILE, "quantity": 1}])
            both = clean_task_materials(session, [{"material_id": TILE, "quantity": 1, "variant": "600 x 600 MM"},
                                                  {"material_id": TILE, "quantity": 2, "variant": "800 x 800 mm"}])
            self.assertEqual([line["variant"] for line in both], ["600 x 600 mm", "800 x 800 mm"])
            # A size the directory dropped may stay on a task that already had it.
            kept = [{"material_id": str(TILE), "quantity": "1", "variant": "1200 x 600 mm"}]
            self.assertEqual(clean_task_materials(session, [{"material_id": TILE, "quantity": 1, "variant": "1200 x 600 mm"}], keep=kept)[0]["variant"], "1200 x 600 mm")
        with self.Session.begin() as session:
            task = session.scalars(select(V2TemplateTask).where(V2TemplateTask.code == "T001")).one()
            task.materials = [{"material_id": str(TILE), "quantity": "40", "vendor_id": str(TILE_CO), "variant": "600 x 600 mm"}]
        project = self.activate_project()
        tile_draft = next(o for o in self.drafts(project["id"])["orders"] if o["vendor"]["name"] == "Tile World")
        self.assertEqual(tile_draft["items"][0]["variant"], "600 x 600 mm")
