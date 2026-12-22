"""Material Directory and material orders: who may add and edit materials,
which vendors may supply them, placing a cart as one order per vendor,
cancelling, the vendor's answer (in the app and on WhatsApp), recording
delivery, and the WhatsApp switch. Same SQLite-ATTACHed-schema harness as
the snag tests."""

from __future__ import annotations

import unittest
import uuid
from datetime import date, timedelta
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import current_user
from app.config import settings
from app.database import get_db
from app.execution_models import FileObject, InboundMessage, OutboxEvent
from app.material_models import Material, MaterialCategory, MaterialImage, MaterialOrder, MaterialOrderFile, MaterialOrderItem, MaterialVendor
from app.models import EmployeeProfile, User, UserRole
from app.project_models import V2AuditEvent, V2Project, V2ProjectMembership
from app.routes.materials_v2 import router as materials_router
from app.services.inbound_message import InboundMessageService
from app.services.materials import MaterialService, ist_today, items_text
from app.services.message_dispatch import MessageDispatchService
from app.services.message_templates import pick_item_variant, render_components, resolve_for
from app.template_models import V2Template, V2TemplateTask, V2TemplateVersion
from app.vendor_models import V2Vendor, V2VendorContact


@compiles(JSONB, "sqlite")
def compile_jsonb_sqlite(_type, _compiler, **_kw):
    return "JSON"


ADMIN_ID = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1")
PM_ID = uuid.UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb2")
SUPERVISOR_ID = uuid.UUID("cccccccc-cccc-4ccc-8ccc-ccccccccccc3")
EMPLOYEE_ID = uuid.UUID("dddddddd-dddd-4ddd-8ddd-ddddddddddd4")
OUTSIDER_ID = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeee5")
PROJECT_ID = uuid.UUID("1a1a1a1a-1111-4111-8111-11111111111a")
ARCHIVED_ID = uuid.UUID("2b2b2b2b-2222-4222-8222-22222222222b")
CEMENT_CO = uuid.UUID("3c3c3c3c-3333-4333-8333-33333333333c")
TILE_CO = uuid.UUID("4d4d4d4d-4444-4444-8444-44444444444d")
LABOUR_CO = uuid.UUID("5e5e5e5e-5555-4555-8555-55555555555e")
BANNED_CO = uuid.UUID("6f6f6f6f-6666-4666-8666-66666666666f")
NO_CONTACT_CO = uuid.UUID("7a7a7a7a-7777-4777-8777-77777777777a")
CEMENT_PHONE = "+919811000001"

USERS = {
    ADMIN_ID: ("Admin", UserRole.admin),
    PM_ID: ("Priya PM", UserRole.project_manager),
    SUPERVISOR_ID: ("Sam Supervisor", UserRole.supervisor),
    EMPLOYEE_ID: ("Eve Employee", UserRole.internal_employee),
    OUTSIDER_ID: ("Omar Outside", UserRole.supervisor),
}


class MaterialDirectoryTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)

        @event.listens_for(self.engine, "connect")
        def attach_schema(dbapi_connection, _connection_record):
            dbapi_connection.execute("ATTACH DATABASE ':memory:' AS siteops_v2")

        for table in (
            User.__table__, EmployeeProfile.__table__, V2Template.__table__, V2TemplateVersion.__table__, V2TemplateTask.__table__,
            V2Project.__table__, V2ProjectMembership.__table__, V2AuditEvent.__table__, FileObject.__table__, OutboxEvent.__table__,
            InboundMessage.__table__, V2Vendor.__table__, V2VendorContact.__table__,
            MaterialCategory.__table__, Material.__table__, MaterialImage.__table__, MaterialVendor.__table__, MaterialOrder.__table__, MaterialOrderItem.__table__, MaterialOrderFile.__table__,
        ):
            table.create(self.engine)
        self.Session = sessionmaker(bind=self.engine, expire_on_commit=False)
        self._seed()

        self.store = {}
        self.patches = [
            patch("app.services.evidence_storage.write", side_effect=lambda key, data, content_type: self.store.__setitem__(key, data)),
            patch("app.services.evidence_storage.read", side_effect=self.store.get),
            patch.object(settings, "material_order_whatsapp_enabled", True),
        ]
        for item in self.patches:
            item.start()

        self.app = FastAPI()
        self.app.include_router(materials_router)

        def override_db():
            with self.Session() as session:
                yield session

        self.app.dependency_overrides[get_db] = override_db
        self.act_as(SUPERVISOR_ID)
        self.app.dependency_overrides[current_user] = lambda: self._actor
        self.client = TestClient(self.app)

    def tearDown(self):
        for item in self.patches:
            item.stop()
        self.client.close()
        self.engine.dispose()

    def act_as(self, user_id):
        name, role = USERS[user_id]
        self._actor = User(id=user_id, name=name, email=f"{user_id}@example.com", role=role, active=True)

    def _seed(self):
        with self.Session.begin() as session:
            for user_id, (name, role) in USERS.items():
                session.add(User(id=user_id, name=name, email=f"{user_id}@example.com", role=role, active=True,
                                 phone=f"+91900000000{str(user_id)[-1]}"))
            session.flush()
            profiles = {}
            for user_id in (PM_ID, SUPERVISOR_ID, EMPLOYEE_ID, OUTSIDER_ID):
                profiles[user_id] = EmployeeProfile(user_id=user_id, employee_code=f"E-{str(user_id)[-1]}", designation="Staff")
                session.add(profiles[user_id])
            for project_id, code, status in ((PROJECT_ID, "P-1", "active"), (ARCHIVED_ID, "P-2", "archived")):
                session.add(V2Project(id=project_id, code=code, name=f"Project {code}", client_name="Client",
                                      site_address="Sector 62, Noida", start_date=date(2026, 1, 1), status=status, created_by=ADMIN_ID))
            session.flush()
            for project_id in (PROJECT_ID, ARCHIVED_ID):
                for user_id, role in ((PM_ID, "project_manager"), (SUPERVISOR_ID, "site_supervisor"), (EMPLOYEE_ID, "internal_employee")):
                    session.add(V2ProjectMembership(project_id=project_id, employee_id=profiles[user_id].id, project_role=role,
                                                    assigned_by=ADMIN_ID, assignment_reason="Seed"))
            for vendor_id, name, sells, status in (
                (CEMENT_CO, "Shree Cement", True, "active"), (TILE_CO, "Tile World", True, "active"),
                (LABOUR_CO, "Ravi Civil Works", False, "active"), (BANNED_CO, "Bad Supplies", True, "blacklisted"),
                (NO_CONTACT_CO, "Quiet Traders", True, "active"),
            ):
                session.add(V2Vendor(id=vendor_id, name=name, contact_person="Owner", phone="+919800000000",
                                     sells_material=sells, status=status,
                                     blacklist_reason="Late" if status == "blacklisted" else None))
            session.flush()
            for vendor_id, phone in ((CEMENT_CO, CEMENT_PHONE), (TILE_CO, "+919811000002"), (LABOUR_CO, "+919811000003"), (BANNED_CO, "+919811000004")):
                session.add(V2VendorContact(vendor_id=vendor_id, name="Mukesh", phone=phone, is_primary=True))

    # ---- helpers ---------------------------------------------------------------

    def add_material(self, name="Cement", unit="bag", vendor_ids=(CEMENT_CO,), **extra):
        return self.client.post("/api/v2/materials", json={"name": name, "unit": unit, "vendor_ids": [str(v) for v in vendor_ids], **extra})

    def material_id(self, **kwargs):
        response = self.add_material(**kwargs)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def place(self, lines, project_id=PROJECT_ID, delivery_date=None, notes=None):
        return self.client.post("/api/v2/material-orders", json={
            "project_id": str(project_id), "delivery_date": (delivery_date or ist_today() + timedelta(days=2)).isoformat(),
            "notes": notes, "items": lines,
        })

    def one_order(self):
        cement = self.material_id()
        response = self.place([{"material_id": cement, "vendor_id": str(CEMENT_CO), "quantity": 50}])
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["orders"][0]

    def events(self, event_type):
        with self.Session() as session:
            return session.scalars(select(OutboxEvent).where(OutboxEvent.event_type == event_type)).all()

    # ---- directory -------------------------------------------------------------

    def test_every_role_with_the_tab_can_add_a_material(self):
        for index, user_id in enumerate((EMPLOYEE_ID, SUPERVISOR_ID, PM_ID, ADMIN_ID)):
            self.act_as(user_id)
            self.assertEqual(self.add_material(name=f"Sand {index}", unit="brass").status_code, 201)

    def test_duplicates_are_refused_whatever_the_case(self):
        self.material_id(name="Cement", specification="OPC 53")
        response = self.add_material(name="  cement ", specification="opc 53")
        self.assertEqual(response.status_code, 409)
        # Another specification or unit is a different material.
        self.assertEqual(self.add_material(name="Cement", specification="PPC").status_code, 201)

    def test_unit_must_come_from_the_list(self):
        self.assertEqual(self.add_material(unit="bags").status_code, 422)

    def test_only_material_suppliers_can_be_a_usual_vendor(self):
        self.assertEqual(self.add_material(vendor_ids=(LABOUR_CO,)).status_code, 422)
        self.assertEqual(self.add_material(vendor_ids=(BANNED_CO,)).status_code, 422)

    def test_only_admin_and_pm_can_edit_or_hide(self):
        material = self.material_id()
        for user_id in (SUPERVISOR_ID, EMPLOYEE_ID):
            self.act_as(user_id)
            self.assertEqual(self.client.patch(f"/api/v2/materials/{material}", json={"active": False}).status_code, 403)
        self.act_as(PM_ID)
        response = self.client.patch(f"/api/v2/materials/{material}", json={"active": False, "vendor_ids": [str(TILE_CO), str(CEMENT_CO)]})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["vendor_ids"], [str(TILE_CO), str(CEMENT_CO)])
        # Hidden materials disappear for staff who can't show them again.
        self.act_as(SUPERVISOR_ID)
        self.assertEqual(self.client.get("/api/v2/materials").json()["materials"], [])
        self.act_as(PM_ID)
        self.assertEqual(len(self.client.get("/api/v2/materials").json()["materials"]), 1)

    # ---- categories and sizes ---------------------------------------------------

    def add_category(self, name, parent_id=None):
        response = self.client.post("/api/v2/material-categories", json={"name": name, "parent_id": parent_id})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def test_categories_nest_three_deep_and_only_admin_or_pm_change_them(self):
        self.act_as(SUPERVISOR_ID)
        self.assertEqual(self.client.post("/api/v2/material-categories", json={"name": "Electrical"}).status_code, 403)
        self.act_as(PM_ID)
        electrical = self.add_category("Electrical")
        routing = self.add_category("Containment & routing", electrical)
        conduits = self.add_category("Conduits & Sleeves", routing)
        response = self.client.post("/api/v2/material-categories", json={"name": "Too deep", "parent_id": conduits})
        self.assertEqual(response.status_code, 422)
        # Same name on the same shelf, whatever the case, is refused; elsewhere it is fine.
        self.assertEqual(self.client.post("/api/v2/material-categories", json={"name": " electrical "}).status_code, 409)
        self.add_category("Electrical", parent_id=self.add_category("Spares"))
        tree = self.client.get("/api/v2/materials").json()["categories"]
        self.assertEqual([(c["name"], c["depth"]) for c in tree][:3], [("Electrical", 1), ("Containment & routing", 2), ("Conduits & Sleeves", 3)])
        self.assertEqual(tree[2]["parent_id"], routing)

    def test_categories_move_and_reorder_without_going_too_deep(self):
        self.act_as(ADMIN_ID)
        electrical = self.add_category("Electrical")
        plumbing = self.add_category("Plumbing")
        routing = self.add_category("Routing", electrical)
        self.add_category("Conduits", routing)
        # Routing has a child, so under another level-2 category it would be 4 deep.
        pipes = self.add_category("Pipes", plumbing)
        self.assertEqual(self.client.patch(f"/api/v2/material-categories/{routing}", json={"parent_id": pipes}).status_code, 422)
        self.assertEqual(self.client.patch(f"/api/v2/material-categories/{electrical}", json={"parent_id": routing}).status_code, 422)
        moved = self.client.patch(f"/api/v2/material-categories/{routing}", json={"parent_id": plumbing})
        self.assertEqual(moved.status_code, 200, moved.text)
        up = self.client.patch(f"/api/v2/material-categories/{plumbing}", json={"move": "up"}).json()["categories"]
        self.assertEqual([c["name"] for c in up if c["depth"] == 1], ["Plumbing", "Electrical"])
        renamed = self.client.patch(f"/api/v2/material-categories/{pipes}", json={"name": "Pipes & fittings"}).json()["categories"]
        self.assertIn("Pipes & fittings", [c["name"] for c in renamed])

    def test_removing_a_category_moves_its_materials_up(self):
        self.act_as(ADMIN_ID)
        electrical = self.add_category("Electrical")
        conduits = self.add_category("Conduits", electrical)
        material = self.material_id(name="Conduit", unit="piece", category_id=conduits)
        self.assertEqual(self.client.delete(f"/api/v2/material-categories/{electrical}").status_code, 409)
        self.assertEqual(self.client.delete(f"/api/v2/material-categories/{conduits}").status_code, 200)
        listed = {m["id"]: m for m in self.client.get("/api/v2/materials").json()["materials"]}
        self.assertEqual(listed[material]["category_id"], electrical)

    def test_admin_or_pm_moves_many_materials_into_a_category(self):
        cement = self.material_id()
        sand = self.material_id(name="Sand", unit="brass")
        self.act_as(PM_ID)
        civil = self.add_category("Civil")
        self.act_as(SUPERVISOR_ID)
        self.assertEqual(self.client.post("/api/v2/materials/move", json={"material_ids": [cement], "category_id": civil}).status_code, 403)
        self.act_as(PM_ID)
        response = self.client.post("/api/v2/materials/move", json={"material_ids": [cement, sand, cement], "category_id": civil})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["moved"], 2)
        listed = {m["id"]: m["category_id"] for m in self.client.get("/api/v2/materials").json()["materials"]}
        self.assertEqual((listed[cement], listed[sand]), (civil, civil))
        self.client.post("/api/v2/materials/move", json={"material_ids": [sand], "category_id": None})
        self.assertIsNone({m["id"]: m["category_id"] for m in self.client.get("/api/v2/materials").json()["materials"]}[sand])
        self.assertEqual(self.client.post("/api/v2/materials/move", json={"material_ids": [str(uuid.uuid4())], "category_id": civil}).status_code, 404)

    def test_a_material_with_sizes_is_ordered_by_size(self):
        self.act_as(PM_ID)
        conduits = self.add_category("Conduits")
        response = self.add_material(name="Conduit", unit="piece", category_id=conduits, variants=[" 20 mm", "25 mm", "25 MM", "", "32 mm"])
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["variants"], ["20 mm", "25 mm", "32 mm"])
        conduit = response.json()["id"]
        self.act_as(SUPERVISOR_ID)
        line = {"material_id": conduit, "vendor_id": str(CEMENT_CO), "quantity": 10}
        self.assertEqual(self.place([line]).status_code, 422)  # no size
        self.assertEqual(self.place([{**line, "variant": "40 mm"}]).status_code, 422)  # not one of its sizes
        twice = self.place([{**line, "variant": "25 mm"}, {**line, "variant": "25 mm"}])
        self.assertEqual(twice.status_code, 422)
        placed = self.place([{**line, "variant": "25 mm"}, {**line, "variant": "32 MM", "quantity": 4}])
        self.assertEqual(placed.status_code, 201, placed.text)
        items = placed.json()["orders"][0]["items"]
        self.assertEqual([(i["variant"], i["quantity"]) for i in items], [("25 mm", "10"), ("32 mm", "4")])
        message = self.events("material_order.placed")[0].payload
        self.assertEqual(message["item_1"], "Conduit 25 mm - 10 piece")
        # A material without sizes takes none.
        cement = self.material_id()
        self.assertEqual(self.place([{"material_id": cement, "vendor_id": str(CEMENT_CO), "quantity": 1, "variant": "Big"}]).status_code, 422)

    def test_only_admin_and_pm_change_a_materials_sizes(self):
        material = self.material_id(name="Conduit", unit="piece", variants=["20 mm"])
        self.assertEqual(self.client.patch(f"/api/v2/materials/{material}", json={"variants": ["20 mm", "25 mm"]}).status_code, 403)
        self.act_as(PM_ID)
        response = self.client.patch(f"/api/v2/materials/{material}", json={"variants": ["20 mm", "25 mm"]})
        self.assertEqual(response.json()["variants"], ["20 mm", "25 mm"])

    def test_directory_lists_suppliers_and_the_projects_this_person_can_order_for(self):
        data = self.client.get("/api/v2/materials").json()
        self.assertEqual([v["name"] for v in data["vendors"]], ["Bad Supplies", "Quiet Traders", "Shree Cement", "Tile World"])
        self.assertTrue(next(v for v in data["vendors"] if v["name"] == "Bad Supplies")["blocked"])
        self.assertFalse(next(v for v in data["vendors"] if v["name"] == "Quiet Traders")["has_contact"])
        self.assertEqual([p["id"] for p in data["order_projects"]], [str(PROJECT_ID)])
        self.act_as(EMPLOYEE_ID)
        self.assertEqual(self.client.get("/api/v2/materials").json()["order_projects"], [])
        self.act_as(ADMIN_ID)
        self.assertEqual([p["id"] for p in self.client.get("/api/v2/materials").json()["order_projects"]], [str(PROJECT_ID)])

    # ---- placing ----------------------------------------------------------------

    def test_a_cart_with_two_vendors_becomes_two_orders(self):
        cement = self.material_id()
        tiles = self.material_id(name="Floor tile", unit="box", specification="600 x 600 mm", vendor_ids=(TILE_CO,))
        response = self.place([
            {"material_id": cement, "vendor_id": str(CEMENT_CO), "quantity": "50"},
            {"material_id": tiles, "vendor_id": str(TILE_CO), "quantity": 12.5, "note": "Matt finish"},
        ], notes="Deliver before 10 AM")
        self.assertEqual(response.status_code, 201, response.text)
        orders = response.json()["orders"]
        self.assertEqual([(o["code"], o["vendor"]["name"], o["status"]) for o in orders],
                         [("MO1001", "Shree Cement", "sent"), ("MO1002", "Tile World", "sent")])
        self.assertEqual(orders[1]["items"][0]["quantity"], "12.5")
        self.assertEqual(orders[1]["items"][0]["specification"], "600 x 600 mm")
        placed = self.events("material_order.placed")
        self.assertEqual(len(placed), 2)
        self.assertEqual(placed[0].payload["items_label"], "Cement - 50 bag")
        self.assertEqual(placed[0].payload["order_notes"], "Deliver before 10 AM")

    def test_order_items_keep_their_own_copy_of_the_material(self):
        order = self.one_order()
        self.act_as(PM_ID)
        self.client.patch(f"/api/v2/materials/{order['items'][0]['material_id']}", json={"name": "Cement OPC"})
        self.assertEqual(self.client.get(f"/api/v2/material-orders/{order['id']}").json()["items"][0]["material_name"], "Cement")

    def test_who_may_order(self):
        cement = self.material_id()
        line = [{"material_id": cement, "vendor_id": str(CEMENT_CO), "quantity": 1}]
        for user_id, expected in ((EMPLOYEE_ID, 403), (OUTSIDER_ID, 403), (PM_ID, 201), (ADMIN_ID, 201)):
            self.act_as(user_id)
            self.assertEqual(self.place(line).status_code, expected, user_id)
        self.act_as(ADMIN_ID)
        self.assertEqual(self.place(line, project_id=ARCHIVED_ID).status_code, 409)

    def test_vendor_must_sell_material_have_a_contact_and_not_be_blacklisted(self):
        cement = self.material_id()
        for vendor_id in (LABOUR_CO, BANNED_CO, NO_CONTACT_CO):
            response = self.place([{"material_id": cement, "vendor_id": str(vendor_id), "quantity": 1}])
            self.assertEqual(response.status_code, 422, vendor_id)
        with self.Session() as session:
            self.assertEqual(session.scalars(select(MaterialOrder)).all(), [])

    def test_bad_dates_quantities_and_hidden_materials_are_refused(self):
        cement = self.material_id()
        line = {"material_id": cement, "vendor_id": str(CEMENT_CO), "quantity": 1}
        self.assertEqual(self.place([line], delivery_date=ist_today() - timedelta(days=1)).status_code, 422)
        self.assertEqual(self.place([{**line, "quantity": 0}]).status_code, 422)
        self.assertEqual(self.place([line, line]).status_code, 422)
        self.act_as(PM_ID)
        self.client.patch(f"/api/v2/materials/{cement}", json={"active": False})
        self.assertEqual(self.place([line]).status_code, 422)

    def test_nothing_goes_on_whatsapp_while_the_switch_is_off(self):
        with patch.object(settings, "material_order_whatsapp_enabled", False):
            self.one_order()
        self.assertEqual(self.events("material_order.placed"), [])

    # ---- after placing -------------------------------------------------------------

    def test_cancel_needs_a_reason_and_tells_the_vendor(self):
        order = self.one_order()
        url = f"/api/v2/material-orders/{order['id']}/cancel"
        self.assertEqual(self.client.post(url, json={"reason": "no"}).status_code, 422)
        self.act_as(EMPLOYEE_ID)
        self.assertEqual(self.client.post(url, json={"reason": "Ordered elsewhere"}).status_code, 403)
        self.act_as(SUPERVISOR_ID)
        response = self.client.post(url, json={"reason": "Ordered elsewhere"})
        self.assertEqual(response.json()["status"], "cancelled")
        self.assertEqual(self.events("material_order.cancelled")[0].payload["reason"], "Ordered elsewhere")
        self.assertEqual(self.client.post(url, json={"reason": "Again please"}).status_code, 409)

    def test_staff_can_record_the_vendors_answer_once(self):
        order = self.one_order()
        url = f"/api/v2/material-orders/{order['id']}/response"
        response = self.client.post(url, json={"response": "accepted", "note": "Will come at 9"})
        self.assertEqual(response.json()["status"], "accepted")
        self.assertEqual(response.json()["response_channel"], "portal")
        self.assertEqual(self.client.post(url, json={"response": "declined"}).status_code, 409)
        self.assertEqual(self.events("material_order.vendor_responded")[0].payload["response_label"], "Order accepted")

    def test_delivery_in_part_then_in_full(self):
        order = self.one_order()
        item_id = order["items"][0]["id"]
        url = f"/api/v2/material-orders/{order['id']}/delivery"
        response = self.client.post(url, json={"items": [{"item_id": item_id, "received_quantity": 30}], "note": "20 bags tomorrow"})
        self.assertEqual(response.json()["status"], "partly_delivered")
        self.assertEqual(response.json()["items"][0]["received_quantity"], "30")
        response = self.client.post(url, json={})
        self.assertEqual(response.json()["status"], "delivered")
        self.assertEqual(response.json()["items"][0]["received_quantity"], "50")
        self.assertEqual(self.client.post(url, json={}).status_code, 409)

    def test_delivery_photos(self):
        import base64
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
        order = self.one_order()
        response = self.client.post(f"/api/v2/material-orders/{order['id']}/files", files={"file": ("challan.png", png, "image/png")})
        self.assertEqual(response.status_code, 201, response.text)
        file_id = response.json()["files"][0]["id"]
        self.assertEqual(self.client.get(f"/api/v2/material-orders/{order['id']}/files/{file_id}").content, png)

    def test_material_photos(self):
        import base64
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
        cement = self.material_id()  # added by the supervisor
        photo = lambda name="cement.png", body=png, kind="image/png": self.client.post(f"/api/v2/materials/{cement}/images", files={"file": (name, body, kind)})

        response = photo()
        self.assertEqual(response.status_code, 201, response.text)
        material = response.json()
        self.assertEqual(len(material["image_ids"]), 1)
        self.assertTrue(material["can_edit_images"])
        image_id = material["image_ids"][0]
        self.assertEqual(self.client.get(f"/api/v2/materials/{cement}/images/{image_id}").content, png)
        listed = next(m for m in self.client.get("/api/v2/materials").json()["materials"] if m["id"] == cement)
        self.assertEqual(listed["image_ids"], [image_id])

        # A macOS screenshot name (narrow no-break space before "PM") and a
        # Hindi name both download; the header keeps the real name in filename*.
        for name in ("Screenshot 2026-12-22 at 12.42.57\u202fPM.png", "सीमेंट.png"):
            added = photo(name).json()["image_ids"][-1]
            download = self.client.get(f"/api/v2/materials/{cement}/images/{added}")
            self.assertEqual(download.status_code, 200)
            self.assertEqual(download.content, png)
            self.assertIn("filename*=UTF-8''", download.headers["content-disposition"])

        # Only photos; a PDF is refused.
        self.assertEqual(photo("spec.pdf", b"%PDF-1.4 x", "application/pdf").status_code, 422)

        # Someone else who isn't Admin/PM can see the photo but not change it.
        self.act_as(EMPLOYEE_ID)
        self.assertEqual(self.client.get(f"/api/v2/materials/{cement}/images/{image_id}").status_code, 200)
        self.assertEqual(photo().status_code, 403)
        self.assertEqual(self.client.delete(f"/api/v2/materials/{cement}/images/{image_id}").status_code, 403)
        self.assertFalse(next(m for m in self.client.get("/api/v2/materials").json()["materials"] if m["id"] == cement)["can_edit_images"])

        # A PM can change any material's photos, up to six.
        self.act_as(PM_ID)
        for _ in range(3):  # 3 already: cement.png and the two names above
            self.assertEqual(photo().status_code, 201)
        self.assertEqual(photo().status_code, 409)
        response = self.client.delete(f"/api/v2/materials/{cement}/images/{image_id}")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(image_id, response.json()["image_ids"])
        self.assertEqual(self.client.get(f"/api/v2/materials/{cement}/images/{image_id}").status_code, 404)

    def test_orders_are_seen_only_by_the_project_team_and_admins(self):
        order = self.one_order()
        self.act_as(EMPLOYEE_ID)
        self.assertEqual(len(self.client.get("/api/v2/material-orders").json()["orders"]), 1)
        self.assertFalse(self.client.get(f"/api/v2/material-orders/{order['id']}").json()["can_cancel"])
        self.act_as(OUTSIDER_ID)
        self.assertEqual(self.client.get("/api/v2/material-orders").json()["orders"], [])
        self.assertEqual(self.client.get(f"/api/v2/material-orders/{order['id']}").status_code, 404)
        self.act_as(ADMIN_ID)
        self.assertEqual(len(self.client.get("/api/v2/material-orders?status=open").json()["orders"]), 1)

    # ---- WhatsApp ---------------------------------------------------------------------

    def test_vendor_accepts_on_whatsapp_and_the_team_is_told(self):
        order = self.one_order()
        with self.Session() as session:
            result = InboundMessageService(session).process("wamid-1", CEMENT_PHONE, f"orderaccept {order['code']}")
            self.assertEqual(result.processing_status, "processed", result.rejection_reason)
            stored = session.get(MaterialOrder, uuid.UUID(order["id"]))
            self.assertEqual((stored.status, stored.response_channel), ("accepted", "whatsapp"))
        self.assertEqual(self.events("vendor_reply.order_accepted")[0].payload["order_ref"], order["code"])
        notice = self.events("material_order.vendor_responded")[0]
        self.assertEqual(notice.payload["vendor_label"], "Shree Cement (Mukesh)")
        with self.Session() as session:
            recipients = MessageDispatchService(session)._resolve_recipients(notice)
            self.assertEqual(len(recipients), 2)  # the project's PM and Supervisor
            self.assertTrue(all(r.employee_id for r in recipients))
            # A second answer is not recorded.
            again = InboundMessageService(session).process("wamid-2", CEMENT_PHONE, f"ORDERDECLINE {order['code']} out of stock")
            self.assertEqual(again.processing_status, "rejected")
        self.assertEqual(len(self.events("vendor_reply.order_already_answered")), 1)

    def test_accept_works_when_the_vendors_number_is_also_a_staff_number(self):
        # A tester (or a site employee who also supplies material) whose phone
        # is both a staff user and the vendor's contact.
        order = self.one_order()
        with self.Session.begin() as session:
            session.get(User, OUTSIDER_ID).phone = CEMENT_PHONE
        with self.Session() as session:
            result = InboundMessageService(session).process("wamid-shared", CEMENT_PHONE, f"ORDERACCEPT {order['code']}")
            self.assertEqual((result.processing_status, result.matched_identity_type), ("processed", "vendor_contact"))
            self.assertEqual(session.get(MaterialOrder, uuid.UUID(order["id"])).status, "accepted")
            # Anything that isn't a vendor command stays ambiguous, as before.
            other = InboundMessageService(session).process("wamid-shared-2", CEMENT_PHONE, "hello")
            self.assertEqual(other.processing_status, "unmatched")

    def test_accept_works_when_the_vendor_has_the_number_twice_and_it_is_also_staff(self):
        # The vendor has two contacts with one number (e.g. added twice), and
        # that number is also a staff user's: still the vendor's Accept.
        order = self.one_order()
        with self.Session.begin() as session:
            session.get(User, OUTSIDER_ID).phone = CEMENT_PHONE
            primary = session.scalars(select(V2VendorContact).where(V2VendorContact.phone == CEMENT_PHONE)).one()
            session.add(V2VendorContact(vendor_id=primary.vendor_id, name="Mukesh (site)", phone=CEMENT_PHONE, is_primary=False))
        with self.Session() as session:
            result = InboundMessageService(session).process("wamid-twice", CEMENT_PHONE, f"ORDERACCEPT {order['code']}")
            self.assertEqual((result.processing_status, result.matched_identity_type), ("processed", "vendor_contact"))
            self.assertEqual(result.matched_identity_id, primary.id)
            self.assertEqual(session.get(MaterialOrder, uuid.UUID(order["id"])).status, "accepted")

    def test_vendor_cannot_answer_another_vendors_order(self):
        order = self.one_order()
        with self.Session() as session:
            result = InboundMessageService(session).process("wamid-3", "+919811000002", f"ORDERDECLINE {order['code']}")
            self.assertEqual(result.processing_status, "rejected")
            self.assertEqual(session.get(MaterialOrder, uuid.UUID(order["id"])).status, "sent")
        self.assertEqual(len(self.events("vendor_reply.order_not_found")), 1)

    def test_order_message_goes_to_the_vendor_with_accept_and_decline(self):
        self.one_order()
        placed = self.events("material_order.placed")[0]
        with self.Session() as session:
            recipients = MessageDispatchService(session)._resolve_recipients(placed)
        self.assertEqual([r.phone for r in recipients], [CEMENT_PHONE])
        spec = resolve_for("material_order.placed", "vendor")
        components = render_components(spec, {**placed.payload, "project_name": "Project P-1"})
        buttons = [c["parameters"][0]["payload"] for c in components if c.get("sub_type") == "quick_reply"]
        self.assertEqual(buttons, ["ORDERACCEPT MO1001", "ORDERDECLINE MO1001"])
        # With v2 on (as in production) staff never get the vendor's order.
        with patch.object(settings, "whatsapp_templates_v2", True):
            self.assertEqual(resolve_for("material_order.placed", "vendor").meta_template_name, "material_order_new_1")
            self.assertIsNone(resolve_for("material_order.placed", "staff"))

    def test_download_header_survives_any_file_name(self):
        from app.services.template_reference_files import attachment_disposition
        self.assertEqual(attachment_disposition("challan.png"), 'attachment; filename="challan.png"')
        header = attachment_disposition('Screenshot at 12.42.57\u202fPM "x".png')
        header.encode("latin-1")  # what Starlette does with every header
        self.assertEqual(header, "attachment; filename=\"Screenshot at 12.42.57_PM x.png\"; filename*=UTF-8''Screenshot%20at%2012.42.57%E2%80%AFPM%20x.png")
        self.assertTrue(attachment_disposition("सीमेंट.png").startswith('attachment; filename="______.png"'))

    # ---- items as bullets, a PDF for long orders, replies as templates -----------

    def order_with(self, count):
        lines = [{"material_id": self.material_id(name=f"Material {n}"), "vendor_id": str(CEMENT_CO), "quantity": n + 1} for n in range(count)]
        response = self.place(lines)
        self.assertEqual(response.status_code, 201, response.text)
        return self.events("material_order.placed")[-1]

    def vendor_components(self, event, extra=None):
        spec = pick_item_variant(event.event_type, resolve_for(event.event_type, "vendor"), event.payload)
        return spec, render_components(spec, {**event.payload, "project_name": "P", **(extra or {})})

    def test_each_item_gets_its_own_line(self):
        event = self.order_with(3)
        self.assertEqual(event.payload["item_variant"], "3")
        self.assertEqual([event.payload[f"item_{n}"] for n in (1, 2, 3)], ["Material 0 - 1 bag", "Material 1 - 2 bag", "Material 2 - 3 bag"])
        with patch.object(settings, "whatsapp_templates_v2", True):
            spec, components = self.vendor_components(event)
        self.assertEqual(spec.meta_template_name, "material_order_new_3")
        body = next(c for c in components if c["type"] == "body")["parameters"]
        self.assertEqual([p["text"] for p in body[-3:]], ["Material 0 - 1 bag", "Material 1 - 2 bag", "Material 2 - 3 bag"])

    def test_long_orders_list_four_items_and_attach_the_full_list(self):
        stored = {}
        with patch("app.services.evidence_storage.write", side_effect=lambda key, data, kind: stored.update({key: data})):
            event = self.order_with(7)
        payload = event.payload
        self.assertEqual((payload["item_variant"], payload["items_more"], payload["item_4"]), ("list", "3", "Material 3 - 4 bag"))
        self.assertTrue(stored[payload["items_pdf_key"]].startswith(b"%PDF"))
        with patch.object(settings, "whatsapp_templates_v2", True), \
             patch("app.services.evidence_storage.signed_url", return_value="https://files.example/items.pdf?token=x"):
            spec = pick_item_variant(event.event_type, resolve_for(event.event_type, "vendor"), payload)
            with self.Session() as session:
                fields = MessageDispatchService(session)._send_time_fields(event, spec)
        self.assertEqual(spec.meta_template_name, "material_order_new_list")
        header = render_components(spec, fields)[0]
        self.assertEqual(header["parameters"][0]["document"], {"link": "https://files.example/items.pdf?token=x", "filename": f"{payload['order_ref']} item list.pdf"})

    def test_if_the_pdf_cant_be_stored_the_rest_go_on_the_last_line(self):
        with patch("app.services.evidence_storage.write", side_effect=RuntimeError("storage down")):
            event = self.order_with(7)
        self.assertEqual(event.payload["item_variant"], "5")
        self.assertEqual(event.payload["item_5"], "Material 4 - 5 bag; Material 5 - 6 bag; Material 6 - 7 bag")

    def test_the_answer_to_a_vendors_tap_is_a_template(self):
        order = self.one_order()
        with self.Session() as session:
            InboundMessageService(session).process("wamid-r1", CEMENT_PHONE, f"ORDERACCEPT {order['code']}")
        reply = self.events("vendor_reply.order_accepted")[0]
        with patch.object(settings, "whatsapp_templates_v2", True):
            spec = resolve_for(reply.event_type, "vendor")
        self.assertEqual((spec.meta_template_name, spec.session_text), ("material_order_accepted_reply", None))
        self.assertEqual(spec.variable_order, ("order_ref", "delivery_date_label", "site_address", "site_contact"))

    def test_long_item_lists_are_cut_for_whatsapp(self):
        items = [MaterialOrderItem(material_name=f"Material number {n}", unit="piece", quantity=n + 1) for n in range(60)]
        text = items_text(items)
        self.assertLessEqual(len(text), 600)
        self.assertRegex(text, r"\+\d+ more$")


if __name__ == "__main__":
    unittest.main()
