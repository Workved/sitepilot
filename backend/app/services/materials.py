"""Material Directory and material orders.

Who may do what (one place, so every endpoint agrees):

* See the directory and add a material: every signed-in role that has the
  Materials tab (Admin, PM, Supervisor, Internal Employee).
* Edit a material, change its usual vendors, hide or show it, and add,
  rename, move or remove categories: Admin, Super Admin and Project
  Managers. Anyone who adds a material picks one of the existing categories.
* Place an order for a project: Admin / Super Admin, or a PM or Supervisor
  on that project. Completed and archived projects take no orders.
* See orders: Admin / Super Admin see all; anyone else sees the orders of
  projects they are a member of.
* Cancel an order, record the vendor's answer, record what was delivered
  and add delivery photos: Admin / Super Admin, or the project's PM or
  Supervisor, while the order is still open.

Only vendors marked "Sells material?" (`V2Vendor.sells_material`) that are
not blacklisted can be a material's usual vendor or receive an order, and the
vendor needs a contact to send it to.

When `settings.material_order_whatsapp_enabled` is on, placing an order
WhatsApps the vendor (`material_order.placed`, with Accept / Decline buttons
that send ORDERACCEPT / ORDERDECLINE <MO number>), cancelling tells the
vendor (`material_order.cancelled`), and the vendor's answer - on WhatsApp or
recorded here - tells the project's PM and Supervisor
(`material_order.vendor_responded`). While it is off nothing is emitted.

Template tasks can list the materials they need (`V2TemplateTask.materials`,
checked by `clean_task_materials`). When a project is activated,
`create_task_drafts` turns each live task's materials into DRAFT orders - one
per vendor, for delivery on the task's planned start. A draft goes nowhere
until the project's PM or Supervisor (or an Admin) checks the quantities,
vendor and date and sends it; it can also be discarded. The vendor is never
told about a draft.
"""

from __future__ import annotations

import hashlib
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import logging

from app.config import settings
from app.execution_models import FileObject, Task
from app.material_models import (
    MATERIAL_UNITS,
    MAX_CATEGORY_DEPTH,
    MAX_MATERIAL_VARIANTS,
    OPEN_ORDER_STATUSES,
    Material,
    MaterialCategory,
    MaterialOrder,
    MaterialImage,
    MaterialOrderFile,
    MaterialOrderItem,
    MaterialVendor,
)
from app.models import EmployeeProfile, User, UserRole
from app.project_models import V2AuditEvent, V2Project, V2ProjectMembership
from app.services import evidence_storage
from app.services.message_templates import ITEM_VARIANTS, MAX_ITEM_LINES
from app.services.outbox import OutboxService
from app.services.template_reference_files import read_reference_bytes, validate_reference_file
from app.services.vendor_blacklist import vendor_block_reason
from app.vendor_models import V2Vendor, V2VendorContact

logger = logging.getLogger(__name__)

ADMIN_ROLES = {UserRole.super_admin, UserRole.admin}
DIRECTORY_MANAGER_ROLES = ADMIN_ROLES | {UserRole.project_manager}
ORDERING_PROJECT_ROLES = {"project_manager", "site_supervisor"}
CLOSED_PROJECT_STATUSES = {"completed", "archived"}
FIRST_ORDER_NO = 1001
MAX_ITEMS_PER_ORDER = 60
MAX_MATERIAL_IMAGES = 6
# Longest item list sent inside the WhatsApp message; the rest is "+N more".
ITEMS_TEXT_MAX = 600
IST = timezone(timedelta(hours=5, minutes=30), "IST")

STATUS_LABELS = {
    "draft": "Draft", "sent": "Sent", "accepted": "Accepted", "declined": "Declined",
    "partly_delivered": "Partly delivered", "delivered": "Delivered", "cancelled": "Cancelled",
}
RESPONSE_LABELS = {"accepted": "Order accepted", "declined": "Order declined"}
# The vendor's answer to "delivery due tomorrow" (ORDERCONFIRM / ORDERDELAY).
DELIVERY_REPLY_LABELS = {"confirmed": "Will deliver on time", "delayed": "Can't deliver on time"}
# A sent order whose delivery date can still move.
DATE_CHANGE_STATUSES = ("sent", "accepted")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def ist_today(now: datetime | None = None) -> date:
    return (now or _now()).astimezone(IST).date()


def _clean(value: str | None) -> str | None:
    text = " ".join((value or "").split())
    return text or None


def _quantity(value) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise HTTPException(422, "Quantity must be a number.")
    if not number.is_finite() or number <= 0:
        raise HTTPException(422, "Quantity must be more than zero.")
    if number > Decimal("9999999"):
        raise HTTPException(422, "Quantity is too large.")
    return number.quantize(Decimal("0.01"))


def clean_variants(values) -> list[str]:
    """A material's sizes / types: trimmed, in the order given, each once
    (case ignored)."""
    cleaned: list[str] = []
    seen: set[str] = set()
    for value in values or []:
        text = _clean(str(value) if value is not None else None)
        if not text:
            continue
        if len(text) > 60:
            raise HTTPException(422, f"\"{text[:30]}…\" is too long for a size. Keep each size under 60 characters.")
        if text.lower() not in seen:
            seen.add(text.lower())
            cleaned.append(text)
    if len(cleaned) > MAX_MATERIAL_VARIANTS:
        raise HTTPException(422, f"A material can have at most {MAX_MATERIAL_VARIANTS} sizes.")
    return cleaned


def pick_variant(material: Material, value: str | None) -> str | None:
    """The size an order line asks for, spelt as the directory has it. A
    material with sizes needs one; a material without takes none."""
    wanted = _clean(value)
    sizes = list(material.variants or [])
    if not sizes:
        if wanted:
            raise HTTPException(422, f"{material.name} has no sizes to pick from.")
        return None
    if not wanted:
        raise HTTPException(422, f"Pick a size for {material.name}.")
    for size in sizes:
        if size.lower() == wanted.lower():
            return size
    raise HTTPException(422, f"{material.name} doesn't come in {wanted}. Pick one of its sizes.")


def format_quantity(value: Decimal | None) -> str | None:
    if value is None:
        return None
    text = f"{Decimal(value):f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def date_label(value: date) -> str:
    return f"{value.day:02d} {value:%b %Y}"


def item_name(item: MaterialOrderItem) -> str:
    """"Conduit 25 mm (Polycab)": the name, the size ordered, the specification."""
    name = f"{item.material_name} {item.variant}" if item.variant else item.material_name
    return f"{name} ({item.specification})" if item.specification else name


def item_line(item: MaterialOrderItem) -> str:
    """"Cement (OPC 53) - 50 bag": one item, one "•" line in WhatsApp."""
    return f"{item_name(item)} - {format_quantity(item.quantity)} {item.unit}"


def items_text(items: list[MaterialOrderItem]) -> str:
    """One line for WhatsApp (no line breaks are allowed in a template
    field): "Cement (OPC 53) - 50 bag; Sand - 2 brass", cut with "+N more"."""
    parts = []
    for item in items:
        parts.append(item_line(item))
    text = ""
    for index, part in enumerate(parts):
        candidate = f"{text}; {part}" if text else part
        if len(candidate) > ITEMS_TEXT_MAX - 12:
            left = len(parts) - index
            return f"{text}; +{left} more" if text else f"{part[: ITEMS_TEXT_MAX - 12]}… +{left - 1} more"
        text = candidate
    return text


class MaterialService:
    def __init__(self, db: Session):
        self.db = db
        self._roles_cache: dict[tuple, set[str]] = {}

    # ---- access ------------------------------------------------------------

    def _is_admin(self, actor: User) -> bool:
        return actor.role in ADMIN_ROLES

    def project_roles(self, project_id: uuid.UUID, actor: User) -> set[str]:
        key = (project_id, actor.id)
        if key not in self._roles_cache:
            self._roles_cache[key] = set(self.db.scalars(
                select(V2ProjectMembership.project_role)
                .join(EmployeeProfile, EmployeeProfile.id == V2ProjectMembership.employee_id)
                .where(
                    EmployeeProfile.user_id == actor.id,
                    V2ProjectMembership.project_id == project_id,
                    V2ProjectMembership.ends_at.is_(None),
                )
            ))
        return self._roles_cache[key]

    def _member_project_ids(self, actor: User) -> set[uuid.UUID]:
        return set(self.db.scalars(
            select(V2ProjectMembership.project_id)
            .join(EmployeeProfile, EmployeeProfile.id == V2ProjectMembership.employee_id)
            .where(EmployeeProfile.user_id == actor.id, V2ProjectMembership.ends_at.is_(None))
        ))

    def can_manage_directory(self, actor: User) -> bool:
        return actor.role in DIRECTORY_MANAGER_ROLES

    def can_order_for(self, project: V2Project, actor: User) -> bool:
        if project.status in CLOSED_PROJECT_STATUSES:
            return False
        return self._is_admin(actor) or bool(self.project_roles(project.id, actor) & ORDERING_PROJECT_ROLES)

    def _can_see_order(self, order: MaterialOrder, actor: User) -> bool:
        return self._is_admin(actor) or bool(self.project_roles(order.project_id, actor))

    def _can_handle_order(self, order: MaterialOrder, actor: User) -> bool:
        return self._is_admin(actor) or bool(self.project_roles(order.project_id, actor) & ORDERING_PROJECT_ROLES)

    def _audit(self, actor: User | None, action: str, entity_type: str, entity_id: uuid.UUID, reason: str,
               project_id: uuid.UUID | None = None, before=None, after=None, source: str = "portal") -> None:
        self.db.add(V2AuditEvent(
            actor_user_id=actor.id if actor else None, action=action, entity_type=entity_type, entity_id=entity_id,
            project_id=project_id, before_json=before, after_json=after, reason=reason, source=source,
        ))

    # ---- vendors -------------------------------------------------------------

    def _supplier(self, vendor_id: uuid.UUID) -> V2Vendor:
        """A vendor that may supply material right now, or a 422 saying why not."""
        vendor = self.db.get(V2Vendor, vendor_id)
        if vendor is None:
            raise HTTPException(404, "Vendor not found.")
        if not vendor.sells_material:
            raise HTTPException(422, f"{vendor.name} is not marked as selling material. Turn on \"Sells material?\" on the vendor first.")
        blocked = vendor_block_reason(self.db, vendor)
        if blocked:
            raise HTTPException(422, f"{blocked} It can't supply material.")
        return vendor

    def _orderable(self, vendor_id: uuid.UUID) -> V2Vendor:
        """A supplier that can be sent an order: it also needs a contact."""
        vendor = self._supplier(vendor_id)
        if self.db.scalar(select(V2VendorContact.id).where(V2VendorContact.vendor_id == vendor.id).limit(1)) is None:
            raise HTTPException(422, f"{vendor.name} has no contact to send the order to. Add one in the Vendor Hub first.")
        return vendor

    def _suppliers(self) -> list[dict]:
        vendors = self.db.scalars(
            select(V2Vendor).where(V2Vendor.sells_material.is_(True)).order_by(V2Vendor.name)
        ).all()
        contact_vendor_ids = set(self.db.scalars(
            select(V2VendorContact.vendor_id).where(V2VendorContact.vendor_id.in_([v.id for v in vendors] or [uuid.uuid4()]))
        ))
        result = []
        for vendor in vendors:
            blocked = vendor_block_reason(self.db, vendor)
            result.append({
                "id": str(vendor.id), "name": vendor.name, "avatar": vendor.avatar,
                "blocked": bool(blocked), "has_contact": vendor.id in contact_vendor_ids,
            })
        return result

    # ---- directory -----------------------------------------------------------

    def _vendor_ids_by_material(self, material_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
        rows = self.db.execute(
            select(MaterialVendor.material_id, MaterialVendor.vendor_id)
            .where(MaterialVendor.material_id.in_(material_ids or [uuid.uuid4()]))
            .order_by(MaterialVendor.position, MaterialVendor.created_at)
        ).all()
        grouped: dict[uuid.UUID, list[str]] = defaultdict(list)
        for material_id, vendor_id in rows:
            grouped[material_id].append(str(vendor_id))
        return grouped

    def _image_ids_by_material(self, material_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
        rows = self.db.execute(
            select(MaterialImage.material_id, MaterialImage.id)
            .where(MaterialImage.material_id.in_(material_ids or [uuid.uuid4()]))
            .order_by(MaterialImage.position, MaterialImage.created_at)
        ).all()
        grouped: dict[uuid.UUID, list[str]] = defaultdict(list)
        for material_id, image_id in rows:
            grouped[material_id].append(str(image_id))
        return grouped

    def _serialize_material(self, material: Material, vendor_ids: list[str], image_ids: list[str] | None = None, actor: User | None = None) -> dict:
        return {
            "id": str(material.id), "name": material.name, "unit": material.unit,
            "category_id": str(material.category_id) if material.category_id else None,
            "variants": list(material.variants or []),
            "specification": material.specification, "lead_time_days": material.lead_time_days,
            "active": material.active, "vendor_ids": vendor_ids,
            "image_ids": image_ids or [],
            "can_edit_images": bool(actor and self.can_edit_images(material, actor)),
        }

    def _material_out(self, material: Material, actor: User) -> dict:
        return self._serialize_material(
            material,
            self._vendor_ids_by_material([material.id]).get(material.id, []),
            self._image_ids_by_material([material.id]).get(material.id, []),
            actor,
        )

    def directory(self, actor: User) -> dict:
        """Everything the Materials tab needs in one call: the materials
        (hidden ones only for those who can show them again), the material
        suppliers, the projects this person can order for and the units."""
        query = select(Material).order_by(func.lower(Material.name), Material.specification)
        manage = self.can_manage_directory(actor)
        if not manage:
            query = query.where(Material.active.is_(True))
        materials = self.db.scalars(query).all()
        vendor_ids = self._vendor_ids_by_material([m.id for m in materials])
        image_ids = self._image_ids_by_material([m.id for m in materials])

        project_query = select(V2Project).where(V2Project.status.not_in(CLOSED_PROJECT_STATUSES)).order_by(V2Project.name)
        projects = [p for p in self.db.scalars(project_query) if self.can_order_for(p, actor)]
        return {
            "materials": [self._serialize_material(m, vendor_ids.get(m.id, []), image_ids.get(m.id, []), actor) for m in materials],
            "categories": self._categories_out(),
            "units": list(MATERIAL_UNITS),
            "vendors": self._suppliers(),
            "order_projects": [
                {"id": str(p.id), "name": p.name, "code": p.code, "site_address": p.site_address} for p in projects
            ],
            "can_manage": manage,
            # Whether vendors get their orders on WhatsApp yet (see the module docstring).
            "whatsapp_enabled": settings.material_order_whatsapp_enabled,
            "today": ist_today().isoformat(),
        }

    def _check_unit(self, unit: str | None) -> str:
        clean = _clean(unit)
        if clean not in MATERIAL_UNITS:
            raise HTTPException(422, "Pick a unit from the list.")
        return clean

    def _check_duplicate(self, name: str, specification: str | None, unit: str, exclude_id: uuid.UUID | None = None) -> None:
        query = select(Material).where(
            func.lower(Material.name) == name.lower(),
            func.lower(func.coalesce(Material.specification, "")) == (specification or "").lower(),
            Material.unit == unit,
        )
        if exclude_id is not None:
            query = query.where(Material.id != exclude_id)
        existing = self.db.scalar(query.limit(1))
        if existing is not None:
            hidden = "" if existing.active else " (it is hidden - an Admin or PM can show it again)"
            raise HTTPException(409, f"{existing.name} in {unit} is already in the directory{hidden}.")

    def _set_vendors(self, material: Material, vendor_ids: list[uuid.UUID]) -> None:
        unique: list[uuid.UUID] = []
        for vendor_id in vendor_ids:
            if vendor_id not in unique:
                unique.append(vendor_id)
        for vendor_id in unique:
            self._supplier(vendor_id)
        for row in self.db.scalars(select(MaterialVendor).where(MaterialVendor.material_id == material.id)):
            self.db.delete(row)
        self.db.flush()
        for position, vendor_id in enumerate(unique):
            self.db.add(MaterialVendor(material_id=material.id, vendor_id=vendor_id, position=position))

    def create_material(self, actor: User, data: dict) -> dict:
        name = _clean(data.get("name"))
        if not name:
            raise HTTPException(422, "Give the material a name.")
        unit = self._check_unit(data.get("unit"))
        specification = _clean(data.get("specification"))
        self._check_duplicate(name, specification, unit)
        lead = int(data.get("lead_time_days") if data.get("lead_time_days") is not None else 1)
        if not 0 <= lead <= 365:
            raise HTTPException(422, "Lead time must be between 0 and 365 days.")
        material = Material(
            name=name, unit=unit, specification=specification, category_id=self._category_id(data.get("category_id")),
            variants=clean_variants(data.get("variants")), lead_time_days=lead, created_by=actor.id,
        )
        self.db.add(material)
        self.db.flush()
        self._set_vendors(material, data.get("vendor_ids") or [])
        self._audit(actor, "MATERIAL_ADDED", "material", material.id, f"Material added: {name}", after={"name": name, "unit": unit})
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            raise HTTPException(409, f"{name} in {unit} is already in the directory.")
        return self._material_out(material, actor)

    def update_material(self, material_id: uuid.UUID, actor: User, data: dict) -> dict:
        if not self.can_manage_directory(actor):
            raise HTTPException(403, "Only an Admin or Project Manager can change a material.")
        material = self.db.get(Material, material_id)
        if material is None:
            raise HTTPException(404, "Material not found.")
        before = self._serialize_material(material, [])
        if "name" in data:
            name = _clean(data["name"])
            if not name:
                raise HTTPException(422, "Give the material a name.")
            material.name = name
        if "unit" in data:
            material.unit = self._check_unit(data["unit"])
        if "specification" in data:
            material.specification = _clean(data["specification"])
        if "category_id" in data:
            material.category_id = self._category_id(data["category_id"])
        if "variants" in data and data["variants"] is not None:
            material.variants = clean_variants(data["variants"])
        if "lead_time_days" in data and data["lead_time_days"] is not None:
            lead = int(data["lead_time_days"])
            if not 0 <= lead <= 365:
                raise HTTPException(422, "Lead time must be between 0 and 365 days.")
            material.lead_time_days = lead
        if "active" in data and data["active"] is not None:
            material.active = bool(data["active"])
        self._check_duplicate(material.name, material.specification, material.unit, exclude_id=material.id)
        if "vendor_ids" in data and data["vendor_ids"] is not None:
            self._set_vendors(material, data["vendor_ids"])
        self._audit(actor, "MATERIAL_UPDATED", "material", material.id, f"Material changed: {material.name}",
                    before=before, after=self._serialize_material(material, []))
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            raise HTTPException(409, "A material with this name, specification and unit is already in the directory.")
        return self._material_out(material, actor)

    # ---- categories ------------------------------------------------------------

    def _categories_out(self) -> list[dict]:
        """Every category, parents before children, siblings in position order."""
        rows = self.db.scalars(select(MaterialCategory)).all()
        children: dict[uuid.UUID | None, list[MaterialCategory]] = defaultdict(list)
        for row in rows:
            children[row.parent_id].append(row)
        out: list[dict] = []

        def walk(parent_id, depth):
            for row in sorted(children.get(parent_id, []), key=lambda c: (c.position, c.name.lower())):
                out.append({"id": str(row.id), "name": row.name, "parent_id": str(row.parent_id) if row.parent_id else None,
                            "position": row.position, "depth": depth})
                walk(row.id, depth + 1)

        walk(None, 1)
        return out

    def _category_id(self, value) -> uuid.UUID | None:
        if value in (None, ""):
            return None
        category = self.db.get(MaterialCategory, uuid.UUID(str(value)))
        if category is None:
            raise HTTPException(422, "That category is no longer in the directory. Pick another.")
        return category.id

    def _require_category_manager(self, actor: User) -> None:
        if not self.can_manage_directory(actor):
            raise HTTPException(403, "Only an Admin or Project Manager can change categories.")

    def _depth(self, category_id: uuid.UUID | None) -> int:
        """Levels from the top down to this category (a top-level one is 1)."""
        depth = 0
        while category_id is not None:
            depth += 1
            category_id = self.db.get(MaterialCategory, category_id).parent_id
            if depth > MAX_CATEGORY_DEPTH + 1:
                break
        return depth

    def _height(self, category_id: uuid.UUID) -> int:
        """Levels from this category down to its deepest sub-category (1 if none)."""
        kids = self.db.scalars(select(MaterialCategory.id).where(MaterialCategory.parent_id == category_id)).all()
        return 1 + max((self._height(kid) for kid in kids), default=0)

    def _check_category_name(self, name: str, parent_id: uuid.UUID | None, exclude_id: uuid.UUID | None = None) -> None:
        query = select(MaterialCategory).where(
            func.lower(MaterialCategory.name) == name.lower(),
            MaterialCategory.parent_id.is_(None) if parent_id is None else MaterialCategory.parent_id == parent_id,
        )
        if exclude_id is not None:
            query = query.where(MaterialCategory.id != exclude_id)
        if self.db.scalar(query.limit(1)) is not None:
            raise HTTPException(409, f"There is already a category called {name} here.")

    def create_category(self, actor: User, data: dict) -> dict:
        self._require_category_manager(actor)
        name = _clean(data.get("name"))
        if not name:
            raise HTTPException(422, "Give the category a name.")
        parent_id = self._category_id(data.get("parent_id"))
        if self._depth(parent_id) >= MAX_CATEGORY_DEPTH:
            raise HTTPException(422, f"Categories go at most {MAX_CATEGORY_DEPTH} levels deep.")
        self._check_category_name(name, parent_id)
        siblings = MaterialCategory.parent_id.is_(None) if parent_id is None else MaterialCategory.parent_id == parent_id
        position = (self.db.scalar(select(func.max(MaterialCategory.position)).where(siblings)) or 0) + 1
        category = MaterialCategory(name=name, parent_id=parent_id, position=position, created_by=actor.id)
        self.db.add(category)
        self.db.flush()
        self._audit(actor, "MATERIAL_CATEGORY_ADDED", "material_category", category.id, f"Material category added: {name}")
        self._commit_category(name)
        return {"categories": self._categories_out(), "id": str(category.id)}

    def update_category(self, category_id: uuid.UUID, actor: User, data: dict) -> dict:
        """Rename it, move it under another category (or to the top), or move
        it up or down among its siblings (`move`: "up" / "down")."""
        self._require_category_manager(actor)
        category = self.db.get(MaterialCategory, category_id)
        if category is None:
            raise HTTPException(404, "Category not found.")
        if "name" in data and data["name"] is not None:
            name = _clean(data["name"])
            if not name:
                raise HTTPException(422, "Give the category a name.")
            category.name = name
        if "parent_id" in data:
            parent_id = self._category_id(data["parent_id"])
            walk = parent_id
            while walk is not None:
                if walk == category.id:
                    raise HTTPException(422, "A category can't go inside itself.")
                walk = self.db.get(MaterialCategory, walk).parent_id
            if self._depth(parent_id) + self._height(category.id) > MAX_CATEGORY_DEPTH:
                raise HTTPException(422, f"That would make categories more than {MAX_CATEGORY_DEPTH} levels deep.")
            if parent_id != category.parent_id:
                category.parent_id = parent_id
                siblings = MaterialCategory.parent_id.is_(None) if parent_id is None else MaterialCategory.parent_id == parent_id
                category.position = (self.db.scalar(select(func.max(MaterialCategory.position)).where(siblings, MaterialCategory.id != category.id)) or 0) + 1
        self._check_category_name(category.name, category.parent_id, exclude_id=category.id)
        if data.get("move") in ("up", "down"):
            siblings = MaterialCategory.parent_id.is_(None) if category.parent_id is None else MaterialCategory.parent_id == category.parent_id
            row = sorted(self.db.scalars(select(MaterialCategory).where(siblings)).all(), key=lambda c: (c.position, c.name.lower()))
            index = row.index(category)
            other = index - 1 if data["move"] == "up" else index + 1
            if 0 <= other < len(row):
                row[index], row[other] = row[other], row[index]
            for position, item in enumerate(row, start=1):
                item.position = position
        self._audit(actor, "MATERIAL_CATEGORY_CHANGED", "material_category", category.id, f"Material category changed: {category.name}")
        self._commit_category(category.name)
        return {"categories": self._categories_out(), "id": str(category.id)}

    def delete_category(self, category_id: uuid.UUID, actor: User) -> dict:
        """Remove an empty category. Its materials move up to its parent
        category (or become uncategorised); one with sub-categories stays."""
        self._require_category_manager(actor)
        category = self.db.get(MaterialCategory, category_id)
        if category is None:
            raise HTTPException(404, "Category not found.")
        if self.db.scalar(select(MaterialCategory.id).where(MaterialCategory.parent_id == category.id).limit(1)) is not None:
            raise HTTPException(409, f"{category.name} still has sub-categories. Move or remove them first.")
        for material in self.db.scalars(select(Material).where(Material.category_id == category.id)):
            material.category_id = category.parent_id
        self._audit(actor, "MATERIAL_CATEGORY_REMOVED", "material_category", category.id, f"Material category removed: {category.name}")
        self.db.delete(category)
        self.db.commit()
        return {"categories": self._categories_out()}

    def move_materials(self, actor: User, material_ids: list[uuid.UUID], category_id) -> dict:
        """Put several materials in one category (or none) at once."""
        self._require_category_manager(actor)
        target = self._category_id(category_id)
        ids = list(dict.fromkeys(material_ids))
        materials = self.db.scalars(select(Material).where(Material.id.in_(ids or [uuid.uuid4()]))).all()
        if len(materials) != len(ids):
            raise HTTPException(404, "A material is no longer in the directory.")
        for material in materials:
            material.category_id = target
        name = self.db.get(MaterialCategory, target).name if target else "no category"
        self._audit(actor, "MATERIALS_MOVED", "material_category", target or uuid.UUID(int=0),
                    f"{len(materials)} materials moved to {name}", after={"material_ids": [str(m.id) for m in materials]})
        self.db.commit()
        return {"moved": len(materials), "category_id": str(target) if target else None}

    def _commit_category(self, name: str) -> None:
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            raise HTTPException(409, f"There is already a category called {name} here.")

    # ---- material photos -----------------------------------------------------------

    def can_edit_images(self, material: Material, actor: User) -> bool:
        """Admin/PM for any material; anyone else for a material they added,
        so a supervisor can photograph what they just put in the directory."""
        return self.can_manage_directory(actor) or material.created_by == actor.id

    def _material_for_images(self, material_id: uuid.UUID, actor: User) -> Material:
        material = self.db.get(Material, material_id)
        if material is None or (not material.active and not self.can_manage_directory(actor)):
            raise HTTPException(404, "Material not found.")
        return material

    def add_image(self, material_id: uuid.UUID, actor: User, *, data: bytes, filename: str | None, content_type: str | None) -> dict:
        material = self._material_for_images(material_id, actor)
        if not self.can_edit_images(material, actor):
            raise HTTPException(403, "Only an Admin, a Project Manager or the person who added this material can change its photos.")
        count = len(self._image_ids_by_material([material.id]).get(material.id, []))
        if count >= MAX_MATERIAL_IMAGES:
            raise HTTPException(409, f"A material can have up to {MAX_MATERIAL_IMAGES} photos. Remove one first.")
        extension, mime_type, clean_name = validate_reference_file(data, filename, content_type)
        if not mime_type.startswith("image/"):
            raise HTTPException(422, "Add a photo: JPG, PNG or WebP.")
        storage_key = f"materials/{material.id}/{uuid.uuid4().hex}{extension}"
        evidence_storage.write(storage_key, data, mime_type)
        file_object = FileObject(storage_key=storage_key, original_filename=clean_name, mime_type=mime_type,
                                 size_bytes=len(data), checksum=hashlib.sha256(data).hexdigest(), uploaded_by=actor.id)
        self.db.add(file_object)
        self.db.flush()
        self.db.add(MaterialImage(material_id=material.id, file_id=file_object.id, position=count, uploaded_by=actor.id))
        self._audit(actor, "MATERIAL_IMAGE_ADDED", "material", material.id, f"Photo added to material {material.name}", after={"filename": clean_name})
        self.db.commit()
        return self._material_out(material, actor)

    def remove_image(self, material_id: uuid.UUID, image_id: uuid.UUID, actor: User) -> dict:
        material = self._material_for_images(material_id, actor)
        if not self.can_edit_images(material, actor):
            raise HTTPException(403, "Only an Admin, a Project Manager or the person who added this material can change its photos.")
        image = self.db.get(MaterialImage, image_id)
        if image is None or image.material_id != material.id:
            raise HTTPException(404, "Photo not found on this material.")
        self.db.delete(image)
        self._audit(actor, "MATERIAL_IMAGE_REMOVED", "material", material.id, f"Photo removed from material {material.name}")
        self.db.commit()
        return self._material_out(material, actor)

    def read_image(self, material_id: uuid.UUID, image_id: uuid.UUID, actor: User) -> tuple[FileObject, bytes]:
        material = self._material_for_images(material_id, actor)
        image = self.db.get(MaterialImage, image_id)
        file_object = self.db.get(FileObject, image.file_id) if image and image.material_id == material.id else None
        if file_object is None:
            raise HTTPException(404, "Photo not found on this material.")
        return file_object, read_reference_bytes(file_object)

    # ---- orders: reading ---------------------------------------------------------

    def _order(self, order_id: uuid.UUID, actor: User) -> MaterialOrder:
        order = self.db.get(MaterialOrder, order_id)
        if order is None or not self._can_see_order(order, actor):
            raise HTTPException(404, "Order not found.")
        return order

    def _items(self, order_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[MaterialOrderItem]]:
        grouped: dict[uuid.UUID, list[MaterialOrderItem]] = defaultdict(list)
        for item in self.db.scalars(
            select(MaterialOrderItem).where(MaterialOrderItem.order_id.in_(order_ids or [uuid.uuid4()]))
            .order_by(MaterialOrderItem.position)
        ):
            grouped[item.order_id].append(item)
        return grouped

    def serialize_orders(self, orders: list[MaterialOrder], actor: User) -> list[dict]:
        ids = [o.id for o in orders]
        items = self._items(ids)
        files: dict[uuid.UUID, list[dict]] = defaultdict(list)
        for link, file_object in self.db.execute(
            select(MaterialOrderFile, FileObject).join(FileObject, FileObject.id == MaterialOrderFile.file_id)
            .where(MaterialOrderFile.order_id.in_(ids or [uuid.uuid4()])).order_by(MaterialOrderFile.created_at)
        ):
            files[link.order_id].append({"id": str(link.id), "filename": file_object.original_filename, "mime_type": file_object.mime_type})
        projects = {p.id: p for p in self.db.scalars(select(V2Project).where(V2Project.id.in_({o.project_id for o in orders} or {uuid.uuid4()})))}
        vendors = {v.id: v for v in self.db.scalars(select(V2Vendor).where(V2Vendor.id.in_({o.vendor_id for o in orders if o.vendor_id} or {uuid.uuid4()})))}
        task_ids = {o.task_id for o in orders if o.task_id}
        tasks = {t.id: t for t in self.db.scalars(select(Task).where(Task.id.in_(task_ids)))} if task_ids else {}
        user_ids = {u for o in orders for u in (o.placed_by, o.delivered_by, o.cancelled_by) if u}
        names = dict(self.db.execute(select(User.id, User.name).where(User.id.in_(user_ids or {uuid.uuid4()}))).all())
        result = []
        for order in orders:
            project = projects.get(order.project_id)
            vendor = vendors.get(order.vendor_id)
            open_ = order.status in OPEN_ORDER_STATUSES
            draft = order.status == "draft"
            task = tasks.get(order.task_id)
            handle = self._can_handle_order(order, actor) and bool(project and project.status not in CLOSED_PROJECT_STATUSES)
            result.append({
                "id": str(order.id), "code": order.code, "status": order.status, "status_label": STATUS_LABELS[order.status],
                "project": {"id": str(order.project_id), "name": project.name if project else "", "code": project.code if project else "",
                            "site_address": project.site_address if project else ""},
                "vendor": {"id": str(order.vendor_id) if order.vendor_id else None, "name": vendor.name if vendor else "", "avatar": vendor.avatar if vendor else None},
                "task": {"id": str(task.id), "code": task.original_code, "title": task.title,
                         "planned_start_date": task.planned_start_date.isoformat() if task.planned_start_date else None} if task else None,
                "delivery_date": order.delivery_date.isoformat(), "notes": order.notes,
                "placed_by_name": names.get(order.placed_by), "placed_at": order.placed_at.isoformat() if order.placed_at else None,
                "responded_at": order.responded_at.isoformat() if order.responded_at else None,
                "response_channel": order.response_channel, "response_note": order.response_note,
                "delivered_at": order.delivered_at.isoformat() if order.delivered_at else None,
                "delivered_by_name": names.get(order.delivered_by), "delivery_note": order.delivery_note,
                "cancelled_at": order.cancelled_at.isoformat() if order.cancelled_at else None,
                "cancelled_by_name": names.get(order.cancelled_by), "cancel_reason": order.cancel_reason,
                "delivery_reply": order.delivery_reply,
                "delivery_replied_at": order.delivery_replied_at.isoformat() if order.delivery_replied_at else None,
                "items": [{
                    "id": str(item.id), "material_id": str(item.material_id) if item.material_id else None,
                    "material_name": item.material_name, "unit": item.unit, "variant": item.variant, "specification": item.specification,
                    "quantity": format_quantity(item.quantity), "received_quantity": format_quantity(item.received_quantity),
                    "note": item.note,
                } for item in items.get(order.id, [])],
                "files": files.get(order.id, []),
                "can_cancel": handle and open_,
                # Drafts: change, send to the vendor, or throw away.
                "can_edit_draft": handle and draft,
                "can_record_response": handle and order.status == "sent",
                "can_record_delivery": handle and order.status in ("sent", "accepted", "partly_delivered"),
                "can_attach": handle and order.status not in ("cancelled", "draft"),
                "can_change_date": handle and order.status in DATE_CHANGE_STATUSES,
            })
        return result

    def list_orders(self, actor: User, project_id: uuid.UUID | None = None, status: str | None = None) -> dict:
        query = select(MaterialOrder).order_by(MaterialOrder.delivery_date.desc(), MaterialOrder.order_no.desc())
        if not self._is_admin(actor):
            member_ids = self._member_project_ids(actor)
            query = query.where(MaterialOrder.project_id.in_(member_ids or {uuid.uuid4()}))
        if project_id is not None:
            query = query.where(MaterialOrder.project_id == project_id)
        if status == "open":
            query = query.where(MaterialOrder.status.in_(OPEN_ORDER_STATUSES))
        elif status == "drafts":
            query = query.where(MaterialOrder.status == "draft")
        elif status:
            query = query.where(MaterialOrder.status == status)
        orders = self.db.scalars(query.limit(300)).all()
        # How many drafts are waiting, so the tab can point them out.
        drafts = select(func.count(MaterialOrder.id)).where(MaterialOrder.status == "draft")
        if not self._is_admin(actor):
            drafts = drafts.where(MaterialOrder.project_id.in_(self._member_project_ids(actor) or {uuid.uuid4()}))
        if project_id is not None:
            drafts = drafts.where(MaterialOrder.project_id == project_id)
        return {"orders": self.serialize_orders(list(orders), actor), "draft_count": self.db.scalar(drafts) or 0}

    def get_order(self, order_id: uuid.UUID, actor: User) -> dict:
        return self.serialize_orders([self._order(order_id, actor)], actor)[0]

    # ---- orders: placing ---------------------------------------------------------

    def _next_order_no(self) -> int:
        current = self.db.scalar(select(func.max(MaterialOrder.order_no)))
        return max(FIRST_ORDER_NO, (current or 0) + 1)

    def place(self, actor: User, data: dict) -> dict:
        """Places one order per vendor in the cart, all or none."""
        project = self.db.get(V2Project, data.get("project_id"))
        if project is None:
            raise HTTPException(404, "Project not found.")
        if project.status in CLOSED_PROJECT_STATUSES:
            raise HTTPException(409, "This project is closed, so it can't take material orders.")
        if not self.can_order_for(project, actor):
            raise HTTPException(403, "Only an Admin, or this project's PM or Supervisor, can order material for it.")
        delivery_date = data.get("delivery_date")
        if not isinstance(delivery_date, date):
            raise HTTPException(422, "Pick a delivery date.")
        if delivery_date < ist_today():
            raise HTTPException(422, "The delivery date can't be in the past.")
        lines = data.get("items") or []
        if not lines:
            raise HTTPException(422, "Add at least one material to the cart.")

        by_vendor: dict[uuid.UUID, list[tuple[Material, str | None, Decimal, str | None]]] = defaultdict(list)
        seen: set[tuple] = set()
        for line in lines:
            material = self.db.get(Material, line.get("material_id"))
            if material is None:
                raise HTTPException(404, "A material in the cart is no longer in the directory.")
            if not material.active:
                raise HTTPException(422, f"{material.name} is hidden from the directory and can't be ordered.")
            vendor_id = line.get("vendor_id")
            if vendor_id is None:
                raise HTTPException(422, f"Pick a vendor for {material.name}.")
            variant = pick_variant(material, line.get("variant"))
            key = (vendor_id, material.id, (variant or "").lower())
            if key in seen:
                label = f"{material.name} {variant}" if variant else material.name
                raise HTTPException(422, f"{label} is in the cart twice for the same vendor. Combine the quantities.")
            seen.add(key)
            by_vendor[vendor_id].append((material, variant, _quantity(line.get("quantity")), _clean(line.get("note"))))

        vendors = {}
        for vendor_id, vendor_lines in by_vendor.items():
            vendor = self._orderable(vendor_id)
            if len(vendor_lines) > MAX_ITEMS_PER_ORDER:
                raise HTTPException(422, f"An order can have at most {MAX_ITEMS_PER_ORDER} materials.")
            vendors[vendor_id] = vendor

        notes = _clean(data.get("notes"))
        try:
            orders = self._write_orders(actor, project, delivery_date, notes, by_vendor, vendors)
            self.db.commit()
        except IntegrityError:
            # Someone else took the same MO number at the same moment.
            self.db.rollback()
            raise HTTPException(409, "Another order was placed at the same moment. Please place the order again.")
        return {"orders": self.serialize_orders(orders, actor)}

    def _write_orders(self, actor, project, delivery_date, notes, by_vendor, vendors) -> list[MaterialOrder]:
        order_no = self._next_order_no()
        orders: list[MaterialOrder] = []
        for vendor_id in sorted(by_vendor, key=lambda vid: vendors[vid].name.lower()):
            order = MaterialOrder(
                order_no=order_no, project_id=project.id, vendor_id=vendor_id, delivery_date=delivery_date,
                notes=notes, status="sent", placed_by=actor.id, placed_at=_now(),
            )
            order_no += 1
            self.db.add(order)
            self.db.flush()
            for position, (material, variant, quantity, note) in enumerate(by_vendor[vendor_id]):
                self.db.add(MaterialOrderItem(
                    order_id=order.id, material_id=material.id, material_name=material.name, unit=material.unit, variant=variant,
                    specification=material.specification, quantity=quantity, note=note, position=position,
                ))
            self.db.flush()
            self._audit(actor, "MATERIAL_ORDER_PLACED", "material_order", order.id,
                        f"Order {order.code} placed with {vendors[vendor_id].name}", project_id=project.id,
                        after={"code": order.code, "vendor": vendors[vendor_id].name, "delivery_date": delivery_date.isoformat(),
                               "items": len(by_vendor[vendor_id])})
            orders.append(order)
        for order in orders:
            self._emit(order, "material_order.placed")
        return orders

    # ---- drafts from template materials ----------------------------------------

    def _draft(self, order_id: uuid.UUID, actor: User) -> MaterialOrder:
        order = self._order(order_id, actor)
        self._require_handler(order, actor)
        if order.status != "draft":
            raise HTTPException(409, f"Order {order.code} has already been {STATUS_LABELS[order.status].lower()}; only a draft can change here.")
        return order

    def update_draft(self, order_id: uuid.UUID, actor: User, data: dict) -> dict:
        """Change a draft's date, vendor, note or quantities (0 removes a line)."""
        order = self._draft(order_id, actor)
        if data.get("delivery_date") is not None:
            if data["delivery_date"] < ist_today():
                raise HTTPException(422, "The delivery date can't be in the past.")
            order.delivery_date = data["delivery_date"]
        if "vendor_id" in data:
            order.vendor_id = self._supplier(data["vendor_id"]).id if data["vendor_id"] else None
        if "notes" in data:
            order.notes = _clean(data["notes"])
        if data.get("items") is not None:
            items = {item.id: item for item in self._items([order.id]).get(order.id, [])}
            for line in data["items"]:
                item = items.get(line.get("item_id"))
                if item is None:
                    raise HTTPException(404, "A line is not on this draft.")
                quantity = line.get("quantity")
                if quantity is not None and Decimal(str(quantity)) == 0:
                    self.db.delete(item)
                    items.pop(item.id)
                else:
                    item.quantity = _quantity(quantity)
            if not items:
                raise HTTPException(422, "A draft needs at least one material. Discard it instead.")
        self._audit(actor, "MATERIAL_ORDER_DRAFT_CHANGED", "material_order", order.id, f"Draft {order.code} changed", project_id=order.project_id)
        self.db.commit()
        return self.get_order(order.id, actor)

    def send_draft(self, order_id: uuid.UUID, actor: User) -> dict:
        """The PM / Supervisor has checked the draft: it goes to the vendor."""
        order = self._draft(order_id, actor)
        if order.vendor_id is None:
            raise HTTPException(422, "Pick a vendor before sending.")
        vendor = self._orderable(order.vendor_id)
        if order.delivery_date < ist_today():
            raise HTTPException(422, "The delivery date has passed. Pick a new date before sending.")
        if not self._items([order.id]).get(order.id):
            raise HTTPException(422, "A draft needs at least one material.")
        order.status = "sent"
        order.placed_by = actor.id
        order.placed_at = _now()
        self._audit(actor, "MATERIAL_ORDER_PLACED", "material_order", order.id,
                    f"Draft {order.code} sent to {vendor.name}", project_id=order.project_id,
                    after={"code": order.code, "vendor": vendor.name, "delivery_date": order.delivery_date.isoformat(), "from_draft": True})
        self.db.flush()
        self._emit(order, "material_order.placed")
        self.db.commit()
        return self.get_order(order.id, actor)

    def discard_draft(self, order_id: uuid.UUID, actor: User) -> dict:
        """Not needed for this project. The vendor never heard of it."""
        order = self._draft(order_id, actor)
        order.status = "cancelled"
        order.cancelled_at = _now()
        order.cancelled_by = actor.id
        order.cancel_reason = "Draft not needed"
        self._audit(actor, "MATERIAL_ORDER_DRAFT_DISCARDED", "material_order", order.id, f"Draft {order.code} discarded", project_id=order.project_id)
        self.db.commit()
        return self.get_order(order.id, actor)

    # ---- orders: after placing -------------------------------------------------

    def _require_handler(self, order: MaterialOrder, actor: User) -> None:
        project = self.db.get(V2Project, order.project_id)
        if project is None or project.status in CLOSED_PROJECT_STATUSES:
            raise HTTPException(409, "This project is closed, so its orders can't change.")
        if not self._can_handle_order(order, actor):
            raise HTTPException(403, "Only an Admin, or this project's PM or Supervisor, can change this order.")

    def cancel(self, order_id: uuid.UUID, actor: User, reason: str | None) -> dict:
        order = self._order(order_id, actor)
        self._require_handler(order, actor)
        if order.status not in OPEN_ORDER_STATUSES:
            raise HTTPException(409, f"This order is {STATUS_LABELS[order.status].lower()}, so it can't be cancelled.")
        clean = _clean(reason)
        if not clean or len(clean) < 4:
            raise HTTPException(422, "Give a reason (at least 4 characters) for cancelling.")
        before = order.status
        order.status = "cancelled"
        order.cancelled_at = _now()
        order.cancelled_by = actor.id
        order.cancel_reason = clean
        self._audit(actor, "MATERIAL_ORDER_CANCELLED", "material_order", order.id, f"Order {order.code} cancelled: {clean}",
                    project_id=order.project_id, before={"status": before}, after={"status": "cancelled"})
        self._emit(order, "material_order.cancelled")
        self.db.commit()
        return self.get_order(order.id, actor)

    def record_response(self, order: MaterialOrder, response: str, actor: User | None, *, channel: str,
                        note: str | None = None, vendor_contact: V2VendorContact | None = None,
                        idempotency_key: str | None = None) -> MaterialOrder:
        """The vendor's answer to an order - from WhatsApp (`actor` None,
        `vendor_contact` set) or recorded by staff on the vendor's behalf.
        The caller commits."""
        if response not in RESPONSE_LABELS:
            raise HTTPException(422, "Answer must be accepted or declined.")
        if order.status != "sent":
            raise HTTPException(409, f"This order is already {STATUS_LABELS[order.status].lower()}.")
        order.status = response
        order.responded_at = _now()
        order.response_channel = channel
        order.response_note = _clean(note)
        who = f"{vendor_contact.name} on WhatsApp" if vendor_contact else (actor.name if actor else "Vendor")
        self._audit(actor, f"MATERIAL_ORDER_{response.upper()}", "material_order", order.id,
                    f"Order {order.code} {response} ({who})", project_id=order.project_id,
                    before={"status": "sent"}, after={"status": response, "note": order.response_note}, source=channel)
        vendor = self.db.get(V2Vendor, order.vendor_id)
        vendor_label = vendor.name if vendor else "Vendor"
        if vendor_contact is not None:
            vendor_label = f"{vendor_label} ({vendor_contact.name})"
        self._emit(order, "material_order.vendor_responded", extra={
            "response": response, "response_label": RESPONSE_LABELS[response], "vendor_label": vendor_label,
            "note": order.response_note or "-",
        }, idempotency_key=idempotency_key)
        return order

    def change_delivery_date(self, order_id: uuid.UUID, actor: User, new_date: date, reason: str | None) -> dict:
        """Move a sent (or accepted) order to another day. The vendor gets
        the change on WhatsApp and must accept it again, so the order goes
        back to "sent"; its reminders start over for the new date."""
        order = self._order(order_id, actor)
        self._require_handler(order, actor)
        if order.status not in DATE_CHANGE_STATUSES:
            raise HTTPException(409, f"This order is {STATUS_LABELS[order.status].lower()}, so its date can't change.")
        if new_date < ist_today():
            raise HTTPException(422, "The delivery date can't be in the past.")
        if new_date == order.delivery_date:
            raise HTTPException(422, "That is already the delivery date.")
        before, before_status = order.delivery_date, order.status
        order.delivery_date = new_date
        order.status = "sent"
        order.responded_at = order.response_channel = order.response_note = None
        order.delivery_reminded_at = order.delivery_checked_at = None
        order.delivery_reply = order.delivery_replied_at = None
        clean = _clean(reason)
        self._audit(actor, "MATERIAL_ORDER_DATE_CHANGED", "material_order", order.id,
                    f"Order {order.code} moved from {date_label(before)} to {date_label(new_date)}" + (f": {clean}" if clean else ""),
                    project_id=order.project_id, before={"delivery_date": before.isoformat(), "status": before_status},
                    after={"delivery_date": new_date.isoformat(), "status": "sent"})
        self.db.flush()
        self._emit(order, "material_order.changed", extra={
            "change_label": "Delivery date", "before_label": date_label(before), "after_label": date_label(new_date),
        }, idempotency_key=f"material_order.changed:{order.id}:{new_date.isoformat()}:{_now().isoformat()}")
        self.db.commit()
        return self.get_order(order.id, actor)

    def record_delivery_reply(self, order: MaterialOrder, reply: str, vendor_contact: V2VendorContact, *,
                              channel: str, note: str | None = None, idempotency_key: str | None = None) -> MaterialOrder:
        """The vendor's tap on "delivery due tomorrow". "Will deliver" on an
        order never accepted also accepts it. "Can't deliver" tells the PM
        and Supervisor. The caller commits."""
        if reply not in DELIVERY_REPLY_LABELS:
            raise HTTPException(422, "Answer must be confirmed or delayed.")
        if order.status not in DATE_CHANGE_STATUSES:
            raise HTTPException(409, f"This order is already {STATUS_LABELS[order.status].lower()}.")
        if reply == "confirmed" and order.status == "sent":
            self.record_response(order, "accepted", None, channel=channel, note=note, vendor_contact=vendor_contact,
                                 idempotency_key=f"{idempotency_key}:accepted" if idempotency_key else None)
        order.delivery_reply = reply
        order.delivery_replied_at = _now()
        self._audit(None, f"MATERIAL_ORDER_DELIVERY_{reply.upper()}", "material_order", order.id,
                    f"Order {order.code}: {DELIVERY_REPLY_LABELS[reply].lower()} ({vendor_contact.name} on WhatsApp)",
                    project_id=order.project_id, after={"delivery_reply": reply, "note": _clean(note)}, source=channel)
        if reply == "delayed":
            vendor = self.db.get(V2Vendor, order.vendor_id)
            self._emit(order, "material_order.vendor_responded", extra={
                "response": "delayed", "response_label": DELIVERY_REPLY_LABELS[reply],
                "vendor_label": f"{vendor.name if vendor else 'Vendor'} ({vendor_contact.name})", "note": _clean(note) or "-",
            }, idempotency_key=idempotency_key or f"material_order.delivery_delayed:{order.id}:{order.delivery_date.isoformat()}")
        return order

    def respond_in_app(self, order_id: uuid.UUID, actor: User, response: str, note: str | None) -> dict:
        order = self._order(order_id, actor)
        self._require_handler(order, actor)
        self.record_response(order, response, actor, channel="portal", note=note)
        self.db.commit()
        return self.get_order(order.id, actor)

    def record_delivery(self, order_id: uuid.UUID, actor: User, received: list[dict], note: str | None) -> dict:
        """What arrived on site. Items left out count as fully received; a
        smaller amount for any item makes the order "Partly delivered", and
        it can be updated again when the rest comes."""
        order = self._order(order_id, actor)
        self._require_handler(order, actor)
        if order.status not in ("sent", "accepted", "partly_delivered"):
            raise HTTPException(409, f"This order is {STATUS_LABELS[order.status].lower()}, so delivery can't be recorded.")
        items = {item.id: item for item in self._items([order.id]).get(order.id, [])}
        given: dict[uuid.UUID, Decimal] = {}
        for entry in received or []:
            item = items.get(entry.get("item_id"))
            if item is None:
                raise HTTPException(422, "An item is not part of this order.")
            raw = entry.get("received_quantity")
            amount = Decimal("0") if raw in (None, "") else Decimal(str(raw))
            if not amount.is_finite() or amount < 0:
                raise HTTPException(422, "Received amount can't be negative.")
            given[item.id] = amount.quantize(Decimal("0.01"))
        short = False
        for item in items.values():
            item.received_quantity = given.get(item.id, item.quantity)
            if item.received_quantity < item.quantity:
                short = True
        before = order.status
        order.status = "partly_delivered" if short else "delivered"
        order.delivered_at = _now()
        order.delivered_by = actor.id
        order.delivery_note = _clean(note)
        self._audit(actor, "MATERIAL_ORDER_DELIVERED", "material_order", order.id,
                    f"Order {order.code} {STATUS_LABELS[order.status].lower()}", project_id=order.project_id,
                    before={"status": before}, after={"status": order.status,
                    "received": {str(i.id): format_quantity(i.received_quantity) for i in items.values()}})
        self.db.commit()
        return self.get_order(order.id, actor)

    # ---- delivery photos -------------------------------------------------------

    def add_file(self, order_id: uuid.UUID, actor: User, *, data: bytes, filename: str | None, content_type: str | None) -> dict:
        order = self._order(order_id, actor)
        self._require_handler(order, actor)
        if order.status in ("cancelled", "draft"):
            raise HTTPException(409, "This order is cancelled." if order.status == "cancelled" else "Send the draft before adding delivery photos.")
        extension, mime_type, clean_name = validate_reference_file(data, filename, content_type)
        storage_key = f"material-orders/{order.project_id}/{uuid.uuid4().hex}{extension}"
        evidence_storage.write(storage_key, data, mime_type)
        file_object = FileObject(storage_key=storage_key, original_filename=clean_name, mime_type=mime_type,
                                 size_bytes=len(data), checksum=hashlib.sha256(data).hexdigest(), uploaded_by=actor.id)
        self.db.add(file_object)
        self.db.flush()
        self.db.add(MaterialOrderFile(order_id=order.id, file_id=file_object.id, uploaded_by=actor.id))
        self._audit(actor, "MATERIAL_ORDER_FILE_ADDED", "material_order", order.id, f"Photo added to order {order.code}: {clean_name}",
                    project_id=order.project_id, after={"filename": clean_name})
        self.db.commit()
        return self.get_order(order.id, actor)

    def read_file(self, order_id: uuid.UUID, link_id: uuid.UUID, actor: User) -> tuple[FileObject, bytes]:
        order = self._order(order_id, actor)
        link = self.db.get(MaterialOrderFile, link_id)
        file_object = self.db.get(FileObject, link.file_id) if link and link.order_id == order.id else None
        if file_object is None:
            raise HTTPException(404, "File not found on this order.")
        return file_object, read_reference_bytes(file_object)

    # ---- WhatsApp ----------------------------------------------------------------

    def _item_lines(self, order: MaterialOrder, items: list[MaterialOrderItem]) -> dict:
        """One "•" line per item for the vendor's message (see
        message_templates.ITEM_VARIANTS). Past MAX_ITEM_LINES items: four
        lines, the count of the rest, and the full list as a PDF in storage.
        If the PDF can't be stored, the last line lists the rest in one line."""
        lines = [item_line(item) for item in items]
        if len(lines) <= MAX_ITEM_LINES:
            return {"item_variant": str(max(1, len(lines))), **{f"item_{i}": line for i, line in enumerate(lines, start=1)}}
        try:
            key = self._store_items_pdf(order, items)
        except Exception:
            logger.exception("Could not store the item list PDF for %s; listing the rest in one line.", order.code)
            rest = items_text(items[MAX_ITEM_LINES - 1:])
            return {"item_variant": str(MAX_ITEM_LINES), **{f"item_{i}": line for i, line in enumerate(lines[:MAX_ITEM_LINES - 1], start=1)},
                    f"item_{MAX_ITEM_LINES}": rest}
        return {
            "item_variant": "list", **{f"item_{i}": line for i, line in enumerate(lines[:4], start=1)},
            "items_more": str(len(lines) - 4), "items_pdf_key": key, "items_pdf_filename": f"{order.code} item list.pdf",
        }

    def _store_items_pdf(self, order: MaterialOrder, items: list[MaterialOrderItem]) -> str:
        from app.services.material_order_pdf import order_items_pdf

        project = self.db.get(V2Project, order.project_id)
        vendor = self.db.get(V2Vendor, order.vendor_id) if order.vendor_id else None
        pdf = order_items_pdf(
            order_code=order.code, project_name=project.name if project else "", site_address=project.site_address if project else "",
            delivery_label=date_label(order.delivery_date), vendor_name=vendor.name if vendor else "",
            items=[(f"{item.material_name} {item.variant}" if item.variant else item.material_name, item.specification or "",
                    format_quantity(item.quantity), item.unit) for item in items],
        )
        key = f"material-orders/{order.id}/items-{uuid.uuid4().hex[:8]}.pdf"
        evidence_storage.write(key, pdf, "application/pdf")
        return key

    def _emit(self, order: MaterialOrder, event_type: str, extra: dict | None = None, idempotency_key: str | None = None) -> None:
        if not settings.material_order_whatsapp_enabled:
            return
        items = self._items([order.id]).get(order.id, [])
        payload = {
            "order_id": str(order.id), "project_id": str(order.project_id),
            "vendor_id": str(order.vendor_id) if order.vendor_id else None,
            "order_ref": order.code, "order_label": order.code,
            "delivery_date_label": date_label(order.delivery_date),
            "item_count": str(len(items)), "items_label": items_text(items),
            "order_notes": order.notes or "-", "reason": order.cancel_reason or "-",
            **(self._item_lines(order, items) if event_type in ITEM_VARIANTS else {}),
            **(extra or {}),
        }
        OutboxService(self.db).emit(
            event_type=event_type, aggregate_type="material_order", aggregate_id=order.id, payload=payload,
            idempotency_key=idempotency_key or f"{event_type}:{order.id}",
        )


def resolve_order_by_ref(db: Session, ref: str) -> MaterialOrder | None:
    """`MO1042` (any case, with or without a dash) -> that order, or None."""
    text = (ref or "").strip().upper().replace("-", "")
    if text.startswith("MO"):
        text = text[2:]
    if not text.isdigit():
        return None
    return db.scalar(select(MaterialOrder).where(MaterialOrder.order_no == int(text)))


# ---- template task materials ------------------------------------------------------

def clean_task_materials(db: Session, lines: list, keep: list | None = None) -> list[dict]:
    """Check a template task's materials and return them as stored (strings).

    Each material must be in the directory and not hidden - unless the task
    already had it (`keep`), so hiding a material never blocks other edits to
    a task. A material with sizes needs one of them (a size the task already
    had may stay after the directory drops it). A preferred vendor must sell
    material. No material and size twice."""
    kept = {str(line.get("material_id")) for line in (keep or [])}
    kept_sizes = {(str(line.get("material_id")), (line.get("variant") or "").lower()) for line in (keep or [])}
    cleaned: list[dict] = []
    seen: set[str] = set()
    for line in lines:
        data = line if isinstance(line, dict) else line.model_dump()
        material = db.get(Material, uuid.UUID(str(data["material_id"])))
        if material is None:
            raise HTTPException(422, "A material on this task is no longer in the directory.")
        if not material.active and str(material.id) not in kept:
            raise HTTPException(422, f"{material.name} is hidden from the directory.")
        wanted = _clean(data.get("variant"))
        if wanted and (str(material.id), wanted.lower()) in kept_sizes and wanted.lower() not in {v.lower() for v in material.variants or []}:
            variant = wanted
        else:
            variant = pick_variant(material, wanted)
        key = f"{material.id}:{(variant or '').lower()}"
        if key in seen:
            label = f"{material.name} {variant}" if variant else material.name
            raise HTTPException(422, f"{label} is on this task twice. Combine the quantities.")
        seen.add(key)
        vendor_id = data.get("vendor_id")
        if vendor_id:
            vendor = db.get(V2Vendor, uuid.UUID(str(vendor_id)))
            if vendor is None or not vendor.sells_material:
                raise HTTPException(422, "A preferred vendor must be marked \"Sells material?\" in the Vendor Hub.")
        cleaned.append({
            "material_id": str(material.id),
            "quantity": format_quantity(_quantity(data.get("quantity"))),
            "vendor_id": str(vendor_id) if vendor_id else None,
            **({"variant": variant} if variant else {}),
        })
    return cleaned


def create_task_drafts(db: Session, project: V2Project, tasks_by_project_task: dict, actor: User) -> list[MaterialOrder]:
    """At activation: one draft order per (live task, vendor) for the
    materials the task's template lists, to arrive on the task's planned
    start (or today, if that has passed). Tasks without a planned start date
    (pre-activation work) and materials no longer in the directory are
    skipped. Flushes; the caller commits with the activation."""
    from app.project_models import V2ProjectTask
    from app.template_models import V2TemplateTask

    project_tasks = db.scalars(select(V2ProjectTask).where(V2ProjectTask.id.in_(list(tasks_by_project_task) or [uuid.uuid4()]))).all()
    template_ids = {pt.template_task_id for pt in project_tasks if pt.template_task_id}
    template_materials = {
        t.id: list(t.materials or [])
        for t in db.scalars(select(V2TemplateTask).where(V2TemplateTask.id.in_(template_ids or {uuid.uuid4()})))
    }
    if not any(template_materials.values()):
        return []  # most templates list no materials: nothing to do
    service = MaterialService(db)
    today = ist_today()
    order_no = service._next_order_no()
    usual = {}
    drafts: list[MaterialOrder] = []
    for project_task in sorted(project_tasks, key=lambda pt: pt.template_sequence):
        lines = template_materials.get(project_task.template_task_id) or []
        live = tasks_by_project_task.get(project_task.id)
        if not lines or live is None or live.planned_start_date is None:
            continue
        by_vendor: dict[uuid.UUID | None, list[tuple[Material, str | None, Decimal]]] = defaultdict(list)
        for line in lines:
            material = db.get(Material, uuid.UUID(line["material_id"]))
            if material is None:
                continue
            vendor_id = uuid.UUID(line["vendor_id"]) if line.get("vendor_id") else None
            if vendor_id is None:
                if material.id not in usual:
                    ids = service._vendor_ids_by_material([material.id]).get(material.id, [])
                    usual[material.id] = uuid.UUID(ids[0]) if ids else None
                vendor_id = usual[material.id]
            by_vendor[vendor_id].append((material, line.get("variant") or None, Decimal(str(line["quantity"]))))
        for vendor_id, vendor_lines in by_vendor.items():
            order = MaterialOrder(
                order_no=order_no, project_id=project.id, vendor_id=vendor_id, task_id=live.id,
                delivery_date=max(live.planned_start_date, today), status="draft", placed_by=None,
                notes=None,
            )
            order_no += 1
            db.add(order)
            db.flush()
            for position, (material, variant, quantity) in enumerate(vendor_lines):
                db.add(MaterialOrderItem(
                    order_id=order.id, material_id=material.id, material_name=material.name, unit=material.unit, variant=variant,
                    specification=material.specification, quantity=quantity, position=position,
                ))
            service._audit(actor, "MATERIAL_ORDER_DRAFTED", "material_order", order.id,
                           f"Draft {order.code} made for task {live.original_code}", project_id=project.id)
            drafts.append(order)
    db.flush()
    return drafts


def follow_task_dates(db: Session, tasks: list[Task]) -> None:
    """A task's planned start moved. Its drafts move with it (to the new
    start, or today if that has passed) without telling anyone; a sent
    order keeps its date, and the PM and Supervisor are asked whether to
    move it (material_order.task_moved). Flushes; the caller commits."""
    starts = {task.id: task for task in tasks if task.planned_start_date is not None}
    if not starts:
        return
    orders = db.scalars(select(MaterialOrder).where(
        MaterialOrder.task_id.in_(list(starts)), MaterialOrder.status.in_(("draft",) + DATE_CHANGE_STATUSES),
    )).all()
    service = MaterialService(db)
    today = ist_today()
    for order in orders:
        task = starts[order.task_id]
        if order.status == "draft":
            new_date = max(task.planned_start_date, today)
            if new_date != order.delivery_date:
                order.delivery_date = new_date
                order.draft_reminded_at = None
            continue
        if order.delivery_date == task.planned_start_date:
            continue
        vendor = db.get(V2Vendor, order.vendor_id)
        service._emit(order, "material_order.task_moved", extra={
            "vendor_label": vendor.name if vendor else "-",
            "task_label": f"{task.original_code} {task.title}",
            "task_start_label": date_label(task.planned_start_date),
        }, idempotency_key=f"material_order.task_moved:{order.id}:{task.planned_start_date.isoformat()}")
    db.flush()
