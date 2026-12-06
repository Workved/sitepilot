"""Profile pictures: picking an illustration, uploading a photo (re-encoded,
cropped, metadata stripped), removing it, and serving uploaded photos
without a login only at their current random file name."""

from __future__ import annotations

import io
import unittest
import uuid
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import current_user
from app.database import get_db
from app.models import EmployeeProfile, User, UserRole
from app.routes.avatars import router as avatars_router

ME = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1")
OTHER = uuid.UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb2")


def image_bytes(fmt="PNG", size=(300, 200), exif=None):
    out = io.BytesIO()
    Image.new("RGB", size, (200, 80, 40)).save(out, fmt, **({"exif": exif} if exif else {}))
    return out.getvalue()


class UserAvatarTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        User.__table__.create(engine)
        EmployeeProfile.__table__.create(engine)
        self.Session = sessionmaker(bind=engine, expire_on_commit=False)
        with self.Session() as db:
            db.add_all([User(id=ME, name="Prachi K", email="me@example.com", role=UserRole.project_manager, active=True),
                        User(id=OTHER, name="Deepak S", email="d@example.com", role=UserRole.supervisor, active=True)])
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

        def db_override():
            with self.Session() as db:
                yield db

        def user_override():
            with self.Session() as db:
                return db.get(User, ME)

        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[current_user] = user_override
        self.client = TestClient(app)

    def tearDown(self):
        for item in self.patches:
            item.stop()

    def stored_avatar(self):
        with self.Session() as db:
            return db.get(User, ME).avatar

    def upload(self, data, name="photo.png"):
        return self.client.post("/api/users/me/avatar/photo", files={"file": (name, data, "image/png")})

    def test_pick_an_illustration_then_go_back_to_initials(self):
        response = self.client.put("/api/users/me/avatar", json={"preset": "panda"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["avatar"], "preset:panda")
        self.assertEqual(self.stored_avatar(), "preset:panda")

        self.assertEqual(self.client.put("/api/users/me/avatar", json={"preset": None}).json()["avatar"], None)
        self.assertIsNone(self.stored_avatar())

    def test_only_the_bundled_illustrations_are_accepted(self):
        response = self.client.put("/api/users/me/avatar", json={"preset": "https://evil.example/x.png"})
        self.assertEqual(response.status_code, 422)
        self.assertIsNone(self.stored_avatar())

    def test_upload_is_cropped_resized_and_served_publicly_at_its_name(self):
        response = self.upload(image_bytes(size=(300, 200)))
        self.assertEqual(response.status_code, 200, response.text)
        value = response.json()["avatar"]
        self.assertTrue(value.startswith("upload:") and value.endswith(".webp"))
        name = value.removeprefix("upload:")

        photo = self.client.get(f"/api/avatars/{ME}/{name}")
        self.assertEqual(photo.status_code, 200)
        self.assertEqual(photo.headers["content-type"], "image/webp")
        self.assertIn("immutable", photo.headers["cache-control"])
        with Image.open(io.BytesIO(photo.content)) as image:
            self.assertEqual((image.format, image.size), ("WEBP", (256, 256)))

    def test_upload_drops_metadata_such_as_location(self):
        exif = Image.Exif()
        exif[0x8825] = {2: (19.0, 4.0, 0.0)}  # GPSInfo
        exif[0x010F] = "PhoneMaker"
        name = self.upload(image_bytes("JPEG", exif=exif.tobytes()), "p.jpg").json()["avatar"].removeprefix("upload:")
        with Image.open(io.BytesIO(self.files[f"avatars/{ME}/{name}"])) as image:
            self.assertFalse(image.getexif())

    def test_a_new_choice_removes_the_old_photo_and_its_link(self):
        first = self.upload(image_bytes()).json()["avatar"].removeprefix("upload:")
        second = self.upload(image_bytes()).json()["avatar"].removeprefix("upload:")
        self.assertNotEqual(first, second)
        self.assertNotIn(f"avatars/{ME}/{first}", self.files)
        self.assertEqual(self.client.get(f"/api/avatars/{ME}/{first}").status_code, 404)

        self.client.put("/api/users/me/avatar", json={"preset": "cat"})
        self.assertEqual(self.files, {})
        self.assertEqual(self.client.get(f"/api/avatars/{ME}/{second}").status_code, 404)

    def test_files_that_are_not_images_are_refused_and_nothing_changes(self):
        self.client.put("/api/users/me/avatar", json={"preset": "fox"})
        for data in (b"", b"%PDF-1.4 not an image", b"<svg xmlns='http://www.w3.org/2000/svg'/>"):
            self.assertEqual(self.upload(data).status_code, 422)
        self.assertEqual(self.stored_avatar(), "preset:fox")
        self.assertEqual(self.files, {})

    def test_photos_are_not_found_by_guessing(self):
        name = self.upload(image_bytes()).json()["avatar"].removeprefix("upload:")
        self.assertEqual(self.client.get(f"/api/avatars/{ME}/other.webp").status_code, 404)
        self.assertEqual(self.client.get(f"/api/avatars/{OTHER}/{name}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/avatars/{uuid.uuid4()}/{name}").status_code, 404)


if __name__ == "__main__":
    unittest.main()
