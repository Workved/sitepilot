import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import current_user
from app.database import get_db
from app.models import User
from app.services import avatars, evidence_storage
from app.services.serializers import public_user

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


@router.get("/api/avatars/{user_id}/{file_name}")
def avatar_photo(user_id: uuid.UUID, file_name: str, db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if not user or avatars.uploaded_file(user) != file_name:
        raise HTTPException(404, "No such photo.")
    try:
        data = evidence_storage.read(avatars.storage_key(user.id, file_name))
    except evidence_storage.EvidenceStorageError as exc:
        raise HTTPException(503, "Photo temporarily unavailable.") from exc
    if data is None:
        raise HTTPException(404, "No such photo.")
    # The name changes on every upload, so a copy can be kept forever.
    return Response(data, media_type="image/webp", headers={"Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"})
