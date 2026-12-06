"""Profile pictures.

`users.avatar` is one of:
- "preset:<key>"  one of the illustrated avatars bundled with the frontend
                  (frontend/src/features/profile/avatars); only these keys
                  are accepted.
- "upload:<file>" a photo the person uploaded. The server re-encodes every
                  upload (Pillow): it must decode as a real image, it is
                  turned upright, centre-cropped square, resized to 256px
                  and saved as WebP - which also drops metadata such as a
                  phone's GPS location. Stored in the private evidence
                  bucket at avatars/<user id>/<file>.
- NULL            show initials.

Vendors (who never sign in) have the same `avatar` column on
siteops_v2.vendors, set for them by staff; their photos live at
avatars/vendors/<vendor id>/<file>.

Photos are served by GET /api/avatars/<user id>/<file> (and
/api/avatars/vendors/<vendor id>/<file>) without a login, so a plain <img>
can show them. The file name is random and changes on every
upload, so it can't be guessed and can be cached forever.
"""

from __future__ import annotations

import io
import secrets
import uuid

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

from app.services import evidence_storage

PRESETS = (
    "cat", "dog", "panda", "fox", "bunny", "bear",
    "koala", "penguin", "frog", "owl", "tiger", "chick",
)
MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 40_000_000
SIZE = 256


USER = "avatars"
VENDOR = "avatars/vendors"


def storage_key(owner_id: uuid.UUID | str, file_name: str, folder: str = USER) -> str:
    return f"{folder}/{owner_id}/{file_name}"


def uploaded_file(owner) -> str | None:
    """`owner` is a User or a V2Vendor - anything with an `avatar`."""
    value = owner.avatar or ""
    return value.removeprefix("upload:") if value.startswith("upload:") else None


def preset_value(key: str | None) -> str | None:
    if key is None:
        return None
    if key not in PRESETS:
        raise HTTPException(422, "Pick one of the pictures shown.")
    return f"preset:{key}"


def encode_photo(data: bytes) -> bytes:
    if not data:
        raise HTTPException(422, "That file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "That photo is too large. Use one under 8 MB.")
    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.width * probe.height > MAX_PIXELS:
                raise HTTPException(413, "That photo is too large. Use a smaller one.")
            probe.verify()
        with Image.open(io.BytesIO(data)) as image:
            image = ImageOps.exif_transpose(image)
            image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
            image = ImageOps.fit(image, (SIZE, SIZE), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            image.save(out, "WEBP", quality=85, method=4)
            return out.getvalue()
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, "That file isn't a photo we can use. Try a JPG, PNG or WebP image.") from exc


def store_photo(owner_id: uuid.UUID, data: bytes, folder: str = USER) -> str:
    """Re-encode and store; returns the new file name."""
    encoded = encode_photo(data)
    file_name = f"{secrets.token_urlsafe(12)}.webp"
    try:
        evidence_storage.write(storage_key(owner_id, file_name, folder), encoded, "image/webp")
    except evidence_storage.EvidenceStorageError as exc:
        raise HTTPException(exc.status_code if exc.status_code >= 500 else 502, "The photo couldn't be saved. Try again in a moment.") from exc
    return file_name


def forget_photo(owner_id: uuid.UUID, file_name: str | None, folder: str = USER) -> None:
    """Best effort: an old photo left behind costs a few KB, never an error."""
    if not file_name:
        return
    try:
        evidence_storage.delete(storage_key(owner_id, file_name, folder))
    except evidence_storage.EvidenceStorageError:
        pass
