"""Vendor "Sells material?" switch: off by default, set and cleared from the
vendor profile form, left alone when a caller doesn't send it, and shown in
the Vendor Hub data. Reuses the vendor-people harness."""

from __future__ import annotations

from app.routes.communication import router as hub_router
from app.vendor_models import V2Vendor

# Imported as a module so pytest doesn't collect the parent classes here.
from tests import test_vendor_contact_assignments_v2 as people


class VendorSellsMaterialTests(people.VendorContactAssignmentTests):
    def setUp(self):
        super().setUp()
        self.app.include_router(hub_router)
        self.act_as_admin()

    def save_profile(self, **extra):
        return self.client.put(f"/api/communication-hub/contractors/{self.vendor_plumbing_id}", json={
            "name": "Plumbing Co", "engagement_type": "main", "category_ids": [str(self.plumbing_category_id)], **extra,
        })

    def hub_vendor(self):
        vendors = {v["id"]: v for v in self.client.get("/api/communication-hub").json()["vendors"]}
        return vendors[str(self.vendor_plumbing_id)]

    def stored(self):
        with self.Session() as session:
            return session.get(V2Vendor, self.vendor_plumbing_id).sells_material

    def test_off_by_default(self):
        self.assertFalse(self.stored())
        self.assertFalse(self.hub_vendor()["sells_material"])

    def test_turned_on_and_off_from_the_profile(self):
        self.assertEqual(self.save_profile(sells_material=True).status_code, 200)
        self.assertTrue(self.stored())
        self.assertTrue(self.hub_vendor()["sells_material"])
        self.assertEqual(self.save_profile(sells_material=False).status_code, 200)
        self.assertFalse(self.stored())

    def test_left_alone_when_not_sent(self):
        self.save_profile(sells_material=True)
        response = self.save_profile(notes="New notes")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(self.stored())
