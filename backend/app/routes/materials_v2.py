"""Material Directory and material order endpoints. Rules live in
app/services/materials.py."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from app.auth import current_user
from app.database import get_db
from app.models import User
from app.schemas.materials import (
    CategoryCreateIn,
    CategoryUpdateIn,
    DeliveryDateIn, DraftUpdateIn,
    MaterialsMoveIn,
    MaterialCreateIn,
    MaterialUpdateIn,
    OrderCancelIn,
    OrderDeliveryIn,
    OrderPlaceIn,
    OrderResponseIn,
)
from app.services.materials import MaterialService
from app.services.template_reference_files import reference_file_response

router = APIRouter(prefix="/api/v2", tags=["v2-materials"])
MAX_READ = 10 * 1024 * 1024 + 1  # one byte past the cap, so oversize is refused


@router.get("/materials")
def material_directory(actor: User = Depends(current_user), db: Session = Depends(get_db)):
    """Materials, material suppliers, the projects this person can order for, and the units."""
    return MaterialService(db).directory(actor)


@router.post("/materials", status_code=201)
def add_material(payload: MaterialCreateIn, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    return MaterialService(db).create_material(actor, payload.model_dump())


@router.patch("/materials/{material_id}")
def update_material(material_id: uuid.UUID, payload: MaterialUpdateIn, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    # Only the fields actually sent change.
    return MaterialService(db).update_material(material_id, actor, payload.model_dump(exclude_unset=True))


@router.post("/materials/move")
def move_materials(payload: MaterialsMoveIn, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    """Admin / PM: put many materials in one category at once."""
    return MaterialService(db).move_materials(actor, payload.material_ids, payload.category_id)


@router.post("/material-categories", status_code=201)
def add_category(payload: CategoryCreateIn, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    """Returns every category, and the new one's id."""
    return MaterialService(db).create_category(actor, payload.model_dump())


@router.patch("/material-categories/{category_id}")
def update_category(category_id: uuid.UUID, payload: CategoryUpdateIn, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    return MaterialService(db).update_category(category_id, actor, payload.model_dump(exclude_unset=True))


@router.delete("/material-categories/{category_id}")
def delete_category(category_id: uuid.UUID, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    return MaterialService(db).delete_category(category_id, actor)


@router.post("/materials/{material_id}/images", status_code=201)
async def add_material_image(material_id: uuid.UUID, file: UploadFile = File(...), actor: User = Depends(current_user), db: Session = Depends(get_db)):
    data = await file.read(MAX_READ)
    return MaterialService(db).add_image(material_id, actor, data=data, filename=file.filename, content_type=file.content_type)


@router.get("/materials/{material_id}/images/{image_id}")
def material_image(material_id: uuid.UUID, image_id: uuid.UUID, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    file_object, content = MaterialService(db).read_image(material_id, image_id, actor)
    return reference_file_response(file_object, content)


@router.delete("/materials/{material_id}/images/{image_id}")
def remove_material_image(material_id: uuid.UUID, image_id: uuid.UUID, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    return MaterialService(db).remove_image(material_id, image_id, actor)


@router.get("/material-orders")
def list_material_orders(project_id: uuid.UUID | None = None, status: str | None = None,
                         actor: User = Depends(current_user), db: Session = Depends(get_db)):
    return MaterialService(db).list_orders(actor, project_id, status)


@router.post("/material-orders", status_code=201)
def place_material_order(payload: OrderPlaceIn, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    """One order per vendor in the cart."""
    return MaterialService(db).place(actor, payload.model_dump())


@router.get("/material-orders/{order_id}")
def get_material_order(order_id: uuid.UUID, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    return MaterialService(db).get_order(order_id, actor)


@router.patch("/material-orders/{order_id}/draft")
def update_material_order_draft(order_id: uuid.UUID, payload: DraftUpdateIn, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    """Change a draft made from a task's materials (only the fields sent)."""
    return MaterialService(db).update_draft(order_id, actor, payload.model_dump(exclude_unset=True))


@router.post("/material-orders/{order_id}/send")
def send_material_order_draft(order_id: uuid.UUID, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    return MaterialService(db).send_draft(order_id, actor)


@router.post("/material-orders/{order_id}/discard")
def discard_material_order_draft(order_id: uuid.UUID, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    return MaterialService(db).discard_draft(order_id, actor)


@router.patch("/material-orders/{order_id}/delivery-date")
def change_material_order_date(order_id: uuid.UUID, payload: DeliveryDateIn, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    """Move a sent order to another day; the vendor is asked to accept again."""
    return MaterialService(db).change_delivery_date(order_id, actor, payload.delivery_date, payload.reason)


@router.post("/material-orders/{order_id}/cancel")
def cancel_material_order(order_id: uuid.UUID, payload: OrderCancelIn, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    return MaterialService(db).cancel(order_id, actor, payload.reason)


@router.post("/material-orders/{order_id}/response")
def record_material_order_response(order_id: uuid.UUID, payload: OrderResponseIn, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    """Staff record the vendor's answer (e.g. given on a phone call)."""
    return MaterialService(db).respond_in_app(order_id, actor, payload.response, payload.note)


@router.post("/material-orders/{order_id}/delivery")
def record_material_order_delivery(order_id: uuid.UUID, payload: OrderDeliveryIn, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    return MaterialService(db).record_delivery(order_id, actor, [item.model_dump() for item in payload.items], payload.note)


@router.post("/material-orders/{order_id}/files", status_code=201)
async def add_material_order_file(order_id: uuid.UUID, file: UploadFile = File(...), actor: User = Depends(current_user), db: Session = Depends(get_db)):
    data = await file.read(MAX_READ)
    return MaterialService(db).add_file(order_id, actor, data=data, filename=file.filename, content_type=file.content_type)


@router.get("/material-orders/{order_id}/files/{file_id}")
def download_material_order_file(order_id: uuid.UUID, file_id: uuid.UUID, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    file_object, content = MaterialService(db).read_file(order_id, file_id, actor)
    return reference_file_response(file_object, content)
