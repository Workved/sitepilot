"""Material Directory: the materials used on site, the vendors who usually
supply each one, and orders placed with those vendors.

Mirrors supabase/migrations/202612220002_v2_material_directory.sql. Rules
(who may add, edit, order, cancel, record delivery) live in
app/services/materials.py.

An order goes to one vendor. A cart holding materials from several vendors
becomes one order per vendor. Each order item keeps its own copy of the
material's name, unit and specification, so later changes to the directory
never rewrite an order that was already sent.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Numeric, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.project_models import V2_SCHEMA

# Units a material is counted in. A fixed list, so "Cement" isn't stored once
# per spelling of "bag".
MATERIAL_UNITS = (
    "bag", "piece", "box", "sq ft", "sq m", "rft", "metre", "kg", "tonne",
    "litre", "cu ft", "brass", "bundle", "roll", "sheet", "set", "packet",
)

ORDER_STATUSES = ("draft", "sent", "accepted", "declined", "partly_delivered", "delivered", "cancelled")
# A vendor can still answer, the site can still receive, and the order can
# still be cancelled, in these.
OPEN_ORDER_STATUSES = ("sent", "accepted", "partly_delivered")


# Categories nest at most this deep: Electrical > Containment & routing >
# Conduits & Sleeves.
MAX_CATEGORY_DEPTH = 3
# Sizes or types one material comes in ("20 mm", "25 mm"; "1-Way", "2-Way").
MAX_MATERIAL_VARIANTS = 40


class MaterialCategory(Base):
    """A shelf in the Material Directory. Top-level ones (no parent) are the
    trades - Electrical, Plumbing, Civil; each can hold sub-categories, up to
    MAX_CATEGORY_DEPTH levels. Siblings are shown in `position` order."""

    __tablename__ = "material_categories"
    __table_args__ = (
        CheckConstraint("trim(name) <> ''", name="ck_v2_material_categories_name"),
        Index("ix_v2_material_categories_parent", "parent_id"),
        {"schema": V2_SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey(f"{V2_SCHEMA}.material_categories.id", ondelete="RESTRICT"))
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Material(Base):
    __tablename__ = "materials"
    __table_args__ = (
        CheckConstraint("trim(name) <> ''", name="ck_v2_materials_name"),
        CheckConstraint("lead_time_days >= 0", name="ck_v2_materials_lead_time"),
        Index("ix_v2_materials_category", "category"),
        Index("ix_v2_materials_category_id", "category_id"),
        {"schema": V2_SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    # Old free-text category, copied into material_categories by
    # 202612230001; no longer written. Drop once that has run everywhere.
    category: Mapped[str | None] = mapped_column(Text)
    category_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey(f"{V2_SCHEMA}.material_categories.id", ondelete="SET NULL"))
    # The sizes or types it comes in, in display order. Empty: just one kind.
    # An order line for a material with variants names one of them.
    variants: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    # Brand, grade or size, e.g. "OPC 53, UltraTech" or "600 x 600 mm".
    specification: Mapped[str | None] = mapped_column(Text)
    # Days the usual vendor needs between order and delivery.
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    # Hidden materials drop out of the order screen; old orders keep them.
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class MaterialVendor(Base):
    """A vendor who usually supplies a material. The first one (lowest
    `position`) is suggested when the material goes into the cart."""

    __tablename__ = "material_vendors"
    __table_args__ = (
        UniqueConstraint("material_id", "vendor_id", name="uq_v2_material_vendors_pair"),
        Index("ix_v2_material_vendors_vendor", "vendor_id"),
        {"schema": V2_SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    material_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey(f"{V2_SCHEMA}.materials.id", ondelete="CASCADE"), nullable=False)
    vendor_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey(f"{V2_SCHEMA}.vendors.id", ondelete="CASCADE"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class MaterialOrder(Base):
    __tablename__ = "material_orders"
    __table_args__ = (
        UniqueConstraint("order_no", name="uq_v2_material_orders_order_no"),
        CheckConstraint(f"status in {ORDER_STATUSES}", name="ck_v2_material_orders_status"),
        CheckConstraint("status <> 'cancelled' or cancelled_at is not null", name="ck_v2_material_orders_cancelled"),
        CheckConstraint("status in ('draft', 'cancelled') or vendor_id is not null", name="ck_v2_material_orders_vendor"),
        CheckConstraint("delivery_reply is null or delivery_reply in ('confirmed', 'delayed')", name="ck_v2_material_orders_delivery_reply"),
        Index("ix_v2_material_orders_project", "project_id", "delivery_date"),
        Index("ix_v2_material_orders_vendor", "vendor_id"),
        {"schema": V2_SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Shown as MO1001 and typed by vendors in ORDERACCEPT / ORDERDECLINE.
    order_no: Mapped[int] = mapped_column(Integer, nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey(f"{V2_SCHEMA}.projects.id", ondelete="RESTRICT"), nullable=False)
    # Null only on a draft whose material had no preferred or usual vendor.
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey(f"{V2_SCHEMA}.vendors.id", ondelete="RESTRICT"))
    # The live task a draft was made for (template materials); null for cart orders.
    task_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey(f"{V2_SCHEMA}.tasks.id", ondelete="SET NULL"))
    delivery_date: Mapped[date] = mapped_column(Date, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="sent", server_default="sent")
    placed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    placed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    # The vendor's answer, on WhatsApp ('whatsapp') or recorded by staff ('portal').
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    response_channel: Mapped[str | None] = mapped_column(Text)
    response_note: Mapped[str | None] = mapped_column(Text)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    delivery_note: Mapped[str | None] = mapped_column(Text)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    # Reminders already queued (app/services/material_reminders.py); cleared
    # when the delivery date moves.
    draft_reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivery_reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivery_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The vendor's answer to "delivery due tomorrow": 'confirmed' or 'delayed'.
    delivery_reply: Mapped[str | None] = mapped_column(Text)
    delivery_replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    @property
    def code(self) -> str:
        return f"MO{self.order_no}"


class MaterialOrderItem(Base):
    __tablename__ = "material_order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_v2_material_order_items_quantity"),
        CheckConstraint("received_quantity is null or received_quantity >= 0", name="ck_v2_material_order_items_received"),
        Index("ix_v2_material_order_items_order", "order_id"),
        {"schema": V2_SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey(f"{V2_SCHEMA}.material_orders.id", ondelete="CASCADE"), nullable=False)
    material_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey(f"{V2_SCHEMA}.materials.id", ondelete="SET NULL"))
    material_name: Mapped[str] = mapped_column(Text, nullable=False)
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    # The size or type ordered ("25 mm"), when the material has variants.
    variant: Mapped[str | None] = mapped_column(Text)
    specification: Mapped[str | None] = mapped_column(Text)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    received_quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    note: Mapped[str | None] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


class MaterialImage(Base):
    """An optional photo of a material in the directory (up to MAX_MATERIAL_IMAGES)."""

    __tablename__ = "material_images"
    __table_args__ = (
        Index("ix_v2_material_images_material", "material_id"),
        {"schema": V2_SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    material_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey(f"{V2_SCHEMA}.materials.id", ondelete="CASCADE"), nullable=False)
    file_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey(f"{V2_SCHEMA}.file_objects.id", ondelete="CASCADE"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class MaterialOrderFile(Base):
    """A delivery photo (or challan) attached to an order."""

    __tablename__ = "material_order_files"
    __table_args__ = (
        Index("ix_v2_material_order_files_order", "order_id"),
        {"schema": V2_SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey(f"{V2_SCHEMA}.material_orders.id", ondelete="CASCADE"), nullable=False)
    file_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey(f"{V2_SCHEMA}.file_objects.id", ondelete="CASCADE"), nullable=False)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
