"""WhatsApp welcome messages for people added to SiteOps.

- Staff (`invite_user`): `user.created`, or `user.created_with_login` for a
  Project Manager / Supervisor, whose message adds a one-time set-password
  button (see `app.services.account_setup`).
- Vendors: `vendor_contact.created`, for every vendor contact added -
  including the primary contact created with a new vendor.

Nothing is emitted while `settings.welcome_whatsapp_enabled` is off (until
the templates in WHATSAPP_TEMPLATES.md are approved in Meta), so no welcome
fails against a template that does not exist yet and none is sent late, in
bulk, the day the switch is turned on.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.config import settings
from app.models import User
from app.services.account_setup import SETUP_LINK_ROLES
from app.services.outbox import OutboxService
from app.services.whatsapp_role_labels import whatsapp_role_label
from app.vendor_models import V2Vendor, V2VendorContact


def emit_user_welcome(db: Session, user: User) -> None:
    if not settings.welcome_whatsapp_enabled:
        return
    event_type = "user.created_with_login" if user.role in SETUP_LINK_ROLES else "user.created"
    OutboxService(db).emit(
        event_type=event_type,
        aggregate_type="user",
        aggregate_id=user.id,
        payload={
            "user_id": str(user.id),
            "name": user.name,
            "email": user.email,
            "role_label": whatsapp_role_label(account_role=user.role),
        },
        idempotency_key=f"user:{user.id}:user.created",
    )


def emit_vendor_contact_welcome(db: Session, contact: V2VendorContact, vendor: V2Vendor) -> None:
    if not settings.welcome_whatsapp_enabled:
        return
    OutboxService(db).emit(
        event_type="vendor_contact.created",
        aggregate_type="vendor_contact",
        aggregate_id=contact.id,
        payload={
            "vendor_contact_id": str(contact.id),
            "vendor_id": str(vendor.id),
            "contact_name": contact.name,
            "vendor_name": vendor.name,
        },
        idempotency_key=f"vendor_contact:{contact.id}:created",
    )
