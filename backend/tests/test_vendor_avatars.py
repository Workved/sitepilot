"""Vendor pictures: vendors never sign in, so staff who can edit a vendor
set its picture - an illustration or an uploaded photo - and the photo is
served without a login only at its current random file name."""

from __future__ import annotations

import io
import unittest
import uuid
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import current_user
from app.database import get_db
from app.models import EmployeeProfile, User, UserRole
from app.routes.avatars import router as avatars_router
from app.vendor_models import V2Vendor

PM = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1")
SUPERVISOR = uuid.UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb2")
VENDOR = uuid.UUID("cccccccc-cccc-4ccc-8ccc-ccccccccccc3")


def image_bytes(size=(300, 200)):
    out = io.BytesIO()
    Image.new("RGB", size, (40, 80, 200)).save(out, "PNG")
    return out.getvalue()


class VendorAvatarTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

        @event.listens_for(engine, "connect")
        def attach_schema(dbapi_connection, _record):
            dbapi_connection.execute("ATTACH DATABASE ':memory:' AS siteops_v2")

        for table in (User.__table__, EmployeeProfile.__table__, V2Vendor.__table__):
            table.create(engine)
        self.Session = sessionmaker(bind=engine, expire_on_commit=False)
        with self.Session() as db:
            db.add_all([
                User(id=PM, name="Prachi K", email="pm@example.com", role=UserRole.project_manager, active=True),
                User(id=SUPERVISOR, name="Deepak S", email="s@example.com", role=UserRole.supervisor, active=True),
                V2Vendor(id=VENDOR, name="Sharma Electricals", contact_person="R Sharma", phone="+919800000000"),
            ])
            db.commit()

        self.files: dict[str, bytes] = {}
        storage = "app.services.avatars.evidence_storage"
        self.patches = [
            patch(f"{storage}.write", side_effect=lambda key, data, _type: self.files.__setitem__(key, data)),
            patch(f"{storage}.delete", side_effect=lambda key: self.files.pop(key, None)),
            patch("app.routes.avatars.evidence_storage.read", side_effect=lambda key: self.files.get(key)),
        ]
        for item in self.patches:
            item.start()

        app = FastAPI()
        app.include_router(avatars_router)
        self.actor = PM

        def db_override():
            with self.Session() as db:
                yield db

        def user_override():
            with self.Session() as db:
                return db.get(User, self.actor)

        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[current_user] = user_override
        self.client = TestClient(app)

    def tearDown(self):
        for item in self.patches:
            item.stop()

    def stored(self):
        with self.Session() as db:
            return db.get(V2Vendor, VENDOR).avatar

    def upload(self, data=None, vendor=VENDOR):
        return self.client.post(f"/api/vendors/{vendor}/avatar/photo", files={"file": ("p.png", data or image_bytes(), "image/png")})

    def test_staff_pick_an_illustration_for_a_vendor(self):
        response = self.client.put(f"/api/vendors/{VENDOR}/avatar", json={"preset": "owl"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["avatar"], "preset:owl")
        self.assertEqual(self.stored(), "preset:owl")
        self.client.put(f"/api/vendors/{VENDOR}/avatar", json={"preset": None})
        self.assertIsNone(self.stored())

    def test_uploaded_vendor_photo_is_served_at_its_name_and_replaced_cleanly(self):
        first = self.upload().json()["avatar"].removeprefix("upload:")
        self.assertIn(f"avatars/vendors/{VENDOR}/{first}", self.files)
        photo = self.client.get(f"/api/avatars/vendors/{VENDOR}/{first}")
        self.assertEqual(photo.status_code, 200)
        with Image.open(io.BytesIO(photo.content)) as image:
            self.assertEqual((image.format, image.size), ("WEBP", (256, 256)))

        self.client.put(f"/api/vendors/{VENDOR}/avatar", json={"preset": "cat"})
        self.assertEqual(self.files, {})
        self.assertEqual(self.client.get(f"/api/avatars/vendors/{VENDOR}/{first}").status_code, 404)

    def test_supervisors_cannot_change_a_vendor_picture(self):
        self.actor = SUPERVISOR
        self.assertEqual(self.client.put(f"/api/vendors/{VENDOR}/avatar", json={"preset": "owl"}).status_code, 403)
        self.assertEqual(self.upload().status_code, 403)
        self.assertIsNone(self.stored())
        self.assertEqual(self.files, {})

    def test_unknown_vendor_and_bad_input_are_refused(self):
        self.assertEqual(self.client.put(f"/api/vendors/{uuid.uuid4()}/avatar", json={"preset": "owl"}).status_code, 404)
        self.assertEqual(self.client.put(f"/api/vendors/{VENDOR}/avatar", json={"preset": "nope"}).status_code, 422)
        self.assertEqual(self.upload(b"not an image").status_code, 422)
        self.assertIsNone(self.stored())

    def test_vendor_photo_is_not_found_by_guessing_or_via_the_user_path(self):
        name = self.upload().json()["avatar"].removeprefix("upload:")
        self.assertEqual(self.client.get(f"/api/avatars/vendors/{VENDOR}/x.webp").status_code, 404)
        self.assertEqual(self.client.get(f"/api/avatars/{VENDOR}/{name}").status_code, 404)


if __name__ == "__main__":
    unittest.main()
