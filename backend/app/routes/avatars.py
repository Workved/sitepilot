import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import current_user, require_roles
from app.database import get_db
from app.models import User, UserRole
from app.services import avatars, evidence_storage
from app.services.serializers import public_user, public_vendor
from app.vendor_models import V2Vendor

router = APIRouter(tags=["avatars"])


class AvatarPresetIn(BaseModel):
    preset: str | None = None


def _replace(db: Session, actor: User, value: str | None) -> dict:
    # Work on this request's own copy of the row, however `actor` was loaded.
    user = db.get(User, actor.id)
    previous = avatars.uploaded_file(user)
    user.avatar = value
    db.commit()
    if previous and previous != avatars.uploaded_file(user):
        avatars.forget_photo(user.id, previous)
    return public_user(user, db)


@router.put("/api/users/me/avatar")
def set_my_avatar(payload: AvatarPresetIn, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    """Pick an illustrated avatar, or send {"preset": null} to go back to initials."""
    return _replace(db, actor, avatars.preset_value(payload.preset))


@router.post("/api/users/me/avatar/photo")
async def upload_my_photo(file: UploadFile = File(...), actor: User = Depends(current_user), db: Session = Depends(get_db)):
    data = await file.read(avatars.MAX_UPLOAD_BYTES + 1)
    file_name = avatars.store_photo(actor.id, data)
    return _replace(db, actor, f"upload:{file_name}")


# Vendors never sign in, so the people who can edit a vendor set its picture
# (the same roles as PUT /api/vendors/{id}).
vendor_editor = require_roles(UserRole.super_admin, UserRole.admin, UserRole.project_manager)


def _vendor(db: Session, vendor_id: uuid.UUID) -> V2Vendor:
    vendor = db.get(V2Vendor, vendor_id)
    if not vendor:
        raise HTTPException(404, "Vendor not found.")
    return vendor


def _replace_vendor(db: Session, vendor: V2Vendor, value: str | None) -> dict:
    previous = avatars.uploaded_file(vendor)
    vendor.avatar = value
    db.commit()
    if previous and previous != avatars.uploaded_file(vendor):
        avatars.forget_photo(vendor.id, previous, avatars.VENDOR)
    return public_vendor(vendor)


@router.put("/api/vendors/{vendor_id}/avatar")
def set_vendor_avatar(vendor_id: uuid.UUID, payload: AvatarPresetIn, _: User = Depends(vendor_editor), db: Session = Depends(get_db)):
    vendor = _vendor(db, vendor_id)
    return _replace_vendor(db, vendor, avatars.preset_value(payload.preset))


@router.post("/api/vendors/{vendor_id}/avatar/photo")
async def upload_vendor_photo(vendor_id: uuid.UUID, file: UploadFile = File(...), _: User = Depends(vendor_editor), db: Session = Depends(get_db)):
    vendor = _vendor(db, vendor_id)
    data = await file.read(avatars.MAX_UPLOAD_BYTES + 1)
    file_name = avatars.store_photo(vendor.id, data, avatars.VENDOR)
    return _replace_vendor(db, vendor, f"upload:{file_name}")


def _photo_response(owner, file_name: str, folder: str) -> Response:
    if not owner or avatars.uploaded_file(owner) != file_name:
        raise HTTPException(404, "No such photo.")
    try:
        data = evidence_storage.read(avatars.storage_key(owner.id, file_name, folder))
    except evidence_storage.EvidenceStorageError as exc:
        raise HTTPException(503, "Photo temporarily unavailable.") from exc
    if data is None:
        raise HTTPException(404, "No such photo.")
    # The name changes on every upload, so a copy can be kept forever.
    return Response(data, media_type="image/webp", headers={"Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"})


@router.get("/api/avatars/vendors/{vendor_id}/{file_name}")
def vendor_photo(vendor_id: uuid.UUID, file_name: str, db: Session = Depends(get_db)):
    return _photo_response(db.get(V2Vendor, vendor_id), file_name, avatars.VENDOR)


@router.get("/api/avatars/{user_id}/{file_name}")
def avatar_photo(user_id: uuid.UUID, file_name: str, db: Session = Depends(get_db)):
    return _photo_response(db.get(User, user_id), file_name, avatars.USER)
