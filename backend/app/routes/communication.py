"""Vendor Hub, backed by the siteops_v2 vendor schema.

Vendor Hub previously read and wrote the legacy `public.vendors` family
while every project-side feature (mapping, delegation, task assignment)
read `siteops_v2.vendors`. Nothing bridged the two except a one-time
import, so a vendor created here was invisible to projects until someone
re-ran that import by hand. This module now reads and writes the V2
tables directly, which is what closes that gap - a vendor created in
Vendor Hub is immediately mappable to a project.

Two consequences of that move are deliberate:

  * Capability categories are the flat `siteops_v2.capability_categories`
    list, seeded from template phases (see `_ensure_phase_categories` in
    project_vendors_v2.py). The legacy two-level, archivable
    `vendor_categories` tree is gone along with its create/update/delete
    endpoints: those labels drove no behaviour, while a capability only
    means something if its name matches a `Task.phase` exactly - which is
    what `TaskVendorAssignmentService._vendor_matches_task_category`
    compares against. One vocabulary, and it is the one delegation uses.

  * Vendor status changes are recorded as `V2AuditEvent` rows rather than
    the legacy `vendor_status_history` table (never surfaced in the UI).
"""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import current_user, require_roles
from app.database import get_db
from app.models import EmployeeProfile, User, UserRole
from app.project_models import V2AuditEvent, V2Project, V2ProjectMembership
from app.routes.project_vendors_v2 import _ensure_phase_categories
from app.schemas.requests import ContractorProfileIn, ContractorRelationshipIn, VendorContactIn
from app.schemas.vendor_history import VendorFeedbackIn, VendorPastProjectIn
from app.services.vendor_blacklist import BLACKLIST_ROLES, UNBLACKLIST_ROLES, VendorBlacklistService
from app.services.vendor_feedback import (
    ensure_can_review,
    feedback_for_vendors,
    feedback_response,
    pending_reviews,
    review_role_by_project,
    reviewer_role,
    work_history,
)
from app.services.welcome_messages import emit_vendor_contact_welcome
from app.vendor_models import (
    ProjectVendor,
    V2CapabilityCategory,
    V2Vendor,
    V2VendorCapability,
    V2VendorContact,
    V2VendorPastProject,
    V2VendorProjectFeedback,
    TaskVendorAssignment,
    VendorContactProject,
)
from app.execution_models import Task

router = APIRouter(prefix="/api/communication-hub", tags=["communication-hub"])
MANAGER_ROLES = (UserRole.super_admin, UserRole.admin, UserRole.project_manager)
# Work history (past projects) is open to supervisors too: they are the ones
# on site who know what a vendor has done before. Editing/deleting an entry
# is limited to whoever added it, plus admins (see _require_history_owner).
HISTORY_ROLES = (*MANAGER_ROLES, UserRole.supervisor)


class VendorBlacklistIn(BaseModel):
    reason: str
HISTORY_ADMIN_ROLES = {UserRole.super_admin, UserRole.admin}


# Any authenticated non-admin sees only projects they hold an active
# membership on, matching `projects_v2.list_projects`' access model - no
# special case for PM/Supervisor, membership of any role grants visibility.
def visible_v2_projects(user, db):
    statement = select(V2Project).order_by(V2Project.updated_at.desc())
    if user.role not in {UserRole.super_admin, UserRole.admin}:
        employee = db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == user.id))
        if not employee:
            return []
        visible_ids = select(V2ProjectMembership.project_id).where(
            V2ProjectMembership.employee_id == employee.id,
            V2ProjectMembership.ends_at.is_(None),
        )
        statement = statement.where(V2Project.id.in_(visible_ids))
    return db.scalars(statement).all()


def record_vendor_audit(db: Session, actor: User, vendor: V2Vendor, action: str, reason: str, before=None, after=None) -> None:
    """Vendor-scoped audit row. `project_id` is left null - a vendor is not
    owned by any one project (mirrors projects_v2.add_audit's shape)."""
    db.add(V2AuditEvent(
        actor_user_id=actor.id,
        action=action,
        entity_type="vendor",
        entity_id=vendor.id,
        before_json=before,
        after_json=after,
        reason=reason,
    ))


def require_main_vendor(vendor_id, db) -> V2Vendor:
    vendor = db.get(V2Vendor, vendor_id)
    if not vendor:
        raise HTTPException(404, "Main vendor not found.")
    if vendor.engagement_type != "main":
        raise HTTPException(422, "The selected parent must be a main vendor.")
    if vendor.status == "blacklisted":
        raise HTTPException(409, "This main vendor is blacklisted, so it can't receive sub-vendors.")
    return vendor


def resolve_profile_parent(vendor: V2Vendor, requested_parent_id, db):
    parent_id = requested_parent_id or vendor.parent_vendor_id
    if not parent_id:
        raise HTTPException(422, "A parent vendor is required for every sub-vendor.")
    if parent_id == vendor.id:
        raise HTTPException(422, "A vendor cannot be its own parent.")
    require_main_vendor(parent_id, db)
    return parent_id


def set_vendor_capabilities(db: Session, vendor_id: uuid.UUID, category_ids: list[uuid.UUID]) -> None:
    valid = db.scalars(select(V2CapabilityCategory.id).where(V2CapabilityCategory.id.in_(category_ids))).all() if category_ids else []
    if len(set(valid)) != len(set(category_ids)):
        raise HTTPException(400, "One or more capability categories are invalid.")
    db.query(V2VendorCapability).filter(V2VendorCapability.vendor_id == vendor_id).delete()
    db.add_all([V2VendorCapability(vendor_id=vendor_id, category_id=category_id) for category_id in set(category_ids)])


@router.get("")
def get_hub(user: User = Depends(current_user), db: Session = Depends(get_db)):
    # Idempotently ensures the flat capability-category list exists before
    # this route's own "Add main vendor" picker reads it - previously only
    # /api/v2/vendors/capability-categories (the Execution page's vendor
    # panel) triggered this seeding, so a fresh environment where nobody
    # had visited that other screen yet showed "No matching categories"
    # here despite published template phases existing to seed from.
    _ensure_phase_categories(db)
    projects = visible_v2_projects(user, db)
    project_ids = {project.id for project in projects}

    links_query = select(ProjectVendor.id, ProjectVendor.project_id, ProjectVendor.vendor_id).where(
        ProjectVendor.ends_at.is_(None)
    )
    if user.role in {UserRole.project_manager, UserRole.supervisor}:
        links_query = links_query.where(ProjectVendor.project_id.in_(project_ids)) if project_ids else links_query.where(False)
    project_links = db.execute(links_query).all()


    vendors = db.scalars(select(V2Vendor).order_by(V2Vendor.created_at.desc(), V2Vendor.name)).all()
    vendor_ids = {vendor.id for vendor in vendors}
    contacts = db.scalars(
        select(V2VendorContact).where(V2VendorContact.vendor_id.in_(vendor_ids)).order_by(V2VendorContact.is_primary.desc(), V2VendorContact.name)
    ).all() if vendor_ids else []

    categories = db.scalars(select(V2CapabilityCategory).order_by(V2CapabilityCategory.name)).all()
    category_by_id = {item.id: item.name for item in categories}
    capability_links = db.scalars(select(V2VendorCapability).where(V2VendorCapability.vendor_id.in_(vendor_ids))).all() if vendor_ids else []
    category_ids_by_vendor: dict[uuid.UUID, list[uuid.UUID]] = {}
    for link in capability_links:
        category_ids_by_vendor.setdefault(link.vendor_id, []).append(link.category_id)
    vendor_counts = dict(db.execute(select(V2VendorCapability.category_id, func.count()).group_by(V2VendorCapability.category_id)).all())

    parent_status_by_id = {vendor.id: vendor.status for vendor in vendors if vendor.engagement_type == "main"}
    blacklister_ids = {vendor.blacklisted_by for vendor in vendors if vendor.blacklisted_by}
    blacklister_names = dict(db.execute(select(User.id, User.name).where(User.id.in_(blacklister_ids))).all()) if blacklister_ids else {}

    # Which of each vendor's people works on which project (optionally per
    # trade) and which tasks they are the point person for. Same project
    # visibility as everything else on this page.
    contact_ids = [contact.id for contact in contacts]
    contact_project_query = (
        select(VendorContactProject, V2Project.name)
        .join(V2Project, V2Project.id == VendorContactProject.project_id)
        .where(VendorContactProject.contact_id.in_(contact_ids), VendorContactProject.ends_at.is_(None))
    ) if contact_ids else None
    contact_task_query = (
        select(TaskVendorAssignment.id, TaskVendorAssignment.contact_id, TaskVendorAssignment.status, Task.id, Task.title, Task.phase, V2Project.id, V2Project.name)
        .join(Task, Task.id == TaskVendorAssignment.task_id)
        .join(V2Project, V2Project.id == TaskVendorAssignment.project_id)
        .where(
            TaskVendorAssignment.contact_id.in_(contact_ids),
            TaskVendorAssignment.ends_at.is_(None),
            TaskVendorAssignment.status != "declined",
        )
    ) if contact_ids else None
    if contact_ids and user.role not in HISTORY_ADMIN_ROLES:
        visible = list(project_ids) or [uuid.UUID(int=0)]
        contact_project_query = contact_project_query.where(VendorContactProject.project_id.in_(visible))
        contact_task_query = contact_task_query.where(TaskVendorAssignment.project_id.in_(visible))
    contact_projects = db.execute(contact_project_query).all() if contact_ids else []
    contact_tasks = db.execute(contact_task_query).all() if contact_ids else []

    # Work history, part 1: SiteOps projects whose work is over (finished,
    # or the vendor was removed). Visible to everyone who can see the vendor,
    # like the feedback attached to them - see app/services/vendor_feedback.py.
    finished_work = work_history(db, vendor_ids=vendor_ids)
    review_roles = review_role_by_project(db, user) if user.role in (UserRole.project_manager, UserRole.supervisor) else {}

    # Work history, part 2: past projects entered by hand.
    past_projects = db.scalars(
        select(V2VendorPastProject).where(V2VendorPastProject.vendor_id.in_(vendor_ids))
    ).all() if vendor_ids else []
    author_ids = {item.created_by for item in past_projects if item.created_by}
    author_names = dict(db.execute(select(User.id, User.name).where(User.id.in_(author_ids))).all()) if author_ids else {}

    def vendor_categories(vendor_id):
        return [category_by_id[item] for item in category_ids_by_vendor.get(vendor_id, []) if item in category_by_id]

    return {
        "vendors": [{
            "id": str(v.id), "name": v.name,
            # Legacy `vendors.category` (a single free-text column) has no V2
            # equivalent - capabilities are the many-to-many replacement, so
            # this stays for display only, derived from the first of them.
            "category": (vendor_categories(v.id) or ["Other"])[0],
            "category_ids": [str(item) for item in category_ids_by_vendor.get(v.id, [])],
            "categories": vendor_categories(v.id) or ["Other"],
            # Only status shown: blacklisted (own, or the main vendor's for a
            # sub-vendor). 'active' just means "not blacklisted".
            "status": v.status,
            "blacklisted": v.status == "blacklisted",
            "blocked_by_parent": v.status != "blacklisted" and bool(v.parent_vendor_id and parent_status_by_id.get(v.parent_vendor_id) == "blacklisted"),
            "blacklist_reason": v.blacklist_reason,
            "blacklisted_at": v.blacklisted_at.isoformat() if v.blacklisted_at else None,
            "blacklisted_by_name": blacklister_names.get(v.blacklisted_by),
            "engagement_type": v.engagement_type,
            "parent_vendor_id": str(v.parent_vendor_id) if v.parent_vendor_id else None,
            "contact_person": v.contact_person, "phone": v.phone, "whatsapp": v.whatsapp,
            "email": v.email, "address": v.address, "gst_number": v.gst_number,
            "notes": v.notes, "avatar": v.avatar, "sells_material": bool(v.sells_material), "created_at": v.created_at.isoformat(),
        } for v in vendors],
        "contacts": [{
            "id": str(c.id), "vendor_id": str(c.vendor_id), "name": c.name, "designation": c.designation,
            "phone": c.phone, "whatsapp": c.whatsapp, "is_primary": c.is_primary,
        } for c in contacts],
        # Sub-vendor parentage lives solely on `V2Vendor.parent_vendor_id`;
        # the legacy `contractor_relationships` mirror was never migrated
        # (see the V2 vendor migration header). Derived here so the existing
        # directory grouping keeps working off one authoritative source.
        "relationships": [
            {"id": str(v.id), "main_contractor_id": str(v.parent_vendor_id), "subcontractor_id": str(v.id)}
            for v in vendors if v.parent_vendor_id and v.parent_vendor_id in vendor_ids
        ],
        "categories": [{
            "id": str(c.id), "name": c.name,
            # The V2 capability list is flat and derived from template
            # phases, so these three keep the existing client contract
            # without pretending a hierarchy or archive state still exists.
            # `active` false = hidden by an Admin: kept by vendors that have
            # it, left out of pickers.
            "category_type": "service", "parent_id": None, "description": None, "active": c.active,
            "usage_count": vendor_counts.get(c.id, 0),
            "vendor_count": vendor_counts.get(c.id, 0),
            "child_count": 0,
        } for c in categories],
        "projects": [{"id": str(p.id), "name": p.name, "status": p.status} for p in projects],
        "project_vendors": [{"id": str(link.id), "project_id": str(link.project_id), "vendor_id": str(link.vendor_id)} for link in project_links],
        "project_history": [{
            "id": str(entry.mapping_id), "vendor_id": str(entry.vendor_id), "project_id": str(entry.project.id),
            "project_name": entry.project.name, "project_code": entry.project.code, "project_status": entry.project.status,
            "started_at": entry.started_at.isoformat(), "ended_at": entry.ended_at.isoformat() if entry.ended_at else None,
            "removed": entry.removed,
            "can_review": bool(reviewer_role(db, user, entry.project.id, review_roles)),
        } for entry in finished_work],
        "vendor_feedback": feedback_for_vendors(db, vendor_ids),
        "past_projects": [serialize_past_project(item, category_by_id, author_names) for item in sort_past_projects(past_projects)],
        "contact_projects": [{
            "id": str(row.id), "contact_id": str(row.contact_id), "project_id": str(row.project_id), "project_name": project_name,
            "category_id": str(row.category_id) if row.category_id else None,
            "category_name": category_by_id.get(row.category_id) if row.category_id else None,
            "note": row.note,
        } for row, project_name in contact_projects],
        "contact_tasks": [{
            "assignment_id": str(assignment_id), "contact_id": str(contact_id), "status": status,
            "task_id": str(task_id), "task_title": title, "phase": phase,
            "project_id": str(project_id), "project_name": project_name,
        } for assignment_id, contact_id, status, task_id, title, phase, project_id, project_name in contact_tasks],
    }


def _month(value):
    return value.strftime("%Y-%m") if value else None


def sort_past_projects(items):
    # Most recent work first: by end month, then start month; undated last.
    return sorted(items, key=lambda item: (item.end_month or item.start_month or date.min, item.start_month or date.min, item.created_at), reverse=True)


def serialize_past_project(item: V2VendorPastProject, category_by_id: dict, author_names: dict) -> dict:
    return {
        "id": str(item.id), "vendor_id": str(item.vendor_id),
        "project_name": item.project_name, "client_name": item.client_name, "location": item.location,
        "category_id": str(item.category_id) if item.category_id else None,
        "category_name": category_by_id.get(item.category_id) if item.category_id else None,
        "work_description": item.work_description,
        "start_month": _month(item.start_month), "end_month": _month(item.end_month),
        "approx_value": float(item.approx_value) if item.approx_value is not None else None,
        "notes": item.notes,
        "created_by": str(item.created_by) if item.created_by else None,
        "created_by_name": author_names.get(item.created_by),
        "created_at": item.created_at.isoformat() if item.created_at else None,
    }


def _past_project_fields(payload: VendorPastProjectIn, db: Session) -> dict:
    data = payload.model_dump()
    if data["category_id"] and not db.get(V2CapabilityCategory, data["category_id"]):
        raise HTTPException(400, "That category no longer exists.")
    return data


def _require_history_owner(item: V2VendorPastProject, actor: User) -> None:
    if actor.role in HISTORY_ADMIN_ROLES or (item.created_by and item.created_by == actor.id):
        return
    raise HTTPException(403, "Only the person who added this past project, or an admin, can change it.")


def _past_project_response(item: V2VendorPastProject, db: Session) -> dict:
    category = db.get(V2CapabilityCategory, item.category_id) if item.category_id else None
    category_by_id = {category.id: category.name} if category else {}
    author = db.get(User, item.created_by) if item.created_by else None
    return serialize_past_project(item, category_by_id, {author.id: author.name} if author else {})


@router.post("/vendors/{vendor_id}/past-projects")
def create_past_project(vendor_id: uuid.UUID, payload: VendorPastProjectIn, actor: User = Depends(require_roles(*HISTORY_ROLES)), db: Session = Depends(get_db)):
    vendor = db.get(V2Vendor, vendor_id)
    if not vendor:
        raise HTTPException(404, "Vendor not found.")
    item = V2VendorPastProject(vendor_id=vendor_id, created_by=actor.id, **_past_project_fields(payload, db))
    db.add(item)
    db.flush()
    record_vendor_audit(db, actor, vendor, "vendor_past_project_added", "Past project added to work history", None, {"past_project_id": str(item.id), "project_name": item.project_name})
    db.commit()
    db.refresh(item)
    return _past_project_response(item, db)


@router.put("/past-projects/{past_project_id}")
def update_past_project(past_project_id: uuid.UUID, payload: VendorPastProjectIn, actor: User = Depends(require_roles(*HISTORY_ROLES)), db: Session = Depends(get_db)):
    item = db.get(V2VendorPastProject, past_project_id)
    if not item:
        raise HTTPException(404, "Past project not found.")
    _require_history_owner(item, actor)
    for key, value in _past_project_fields(payload, db).items():
        setattr(item, key, value)
    vendor = db.get(V2Vendor, item.vendor_id)
    record_vendor_audit(db, actor, vendor, "vendor_past_project_updated", "Past project updated", None, {"past_project_id": str(item.id), "project_name": item.project_name})
    db.commit()
    db.refresh(item)
    return _past_project_response(item, db)


@router.delete("/past-projects/{past_project_id}")
def delete_past_project(past_project_id: uuid.UUID, actor: User = Depends(require_roles(*HISTORY_ROLES)), db: Session = Depends(get_db)):
    item = db.get(V2VendorPastProject, past_project_id)
    if not item:
        raise HTTPException(404, "Past project not found.")
    _require_history_owner(item, actor)
    vendor = db.get(V2Vendor, item.vendor_id)
    record_vendor_audit(db, actor, vendor, "vendor_past_project_deleted", "Past project removed from work history", {"past_project_id": str(item.id), "project_name": item.project_name}, None)
    db.delete(item)
    db.commit()
    return {"message": "Past project removed."}


# ---- vendor feedback on finished projects --------------------------------
# Rules live in app/services/vendor_feedback.py.

@router.get("/feedback/pending")
def get_pending_feedback(actor: User = Depends(current_user), db: Session = Depends(get_db)):
    return pending_reviews(db, actor)


@router.post("/vendors/{vendor_id}/projects/{project_id}/feedback")
def create_feedback(vendor_id: uuid.UUID, project_id: uuid.UUID, payload: VendorFeedbackIn, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    role = ensure_can_review(db, actor, vendor_id, project_id)
    existing = db.scalar(select(V2VendorProjectFeedback).where(
        V2VendorProjectFeedback.vendor_id == vendor_id, V2VendorProjectFeedback.project_id == project_id,
        V2VendorProjectFeedback.author_user_id == actor.id,
    ))
    if existing:
        raise HTTPException(409, "You have already reviewed this vendor for this project. Edit your review instead.")
    item = V2VendorProjectFeedback(vendor_id=vendor_id, project_id=project_id, author_user_id=actor.id, author_role=role, **payload.model_dump())
    db.add(item)
    db.flush()
    vendor = db.get(V2Vendor, vendor_id)
    record_vendor_audit(db, actor, vendor, "vendor_feedback_added", "Feedback added for a finished project", None,
                        {"feedback_id": str(item.id), "project_id": str(project_id), "rating": item.rating, "would_rehire": item.would_rehire})
    db.commit()
    db.refresh(item)
    return feedback_response(db, item)


@router.put("/feedback/{feedback_id}")
def update_feedback(feedback_id: uuid.UUID, payload: VendorFeedbackIn, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    item = db.get(V2VendorProjectFeedback, feedback_id)
    if not item:
        raise HTTPException(404, "Feedback not found.")
    if item.author_user_id != actor.id:
        raise HTTPException(403, "Only the person who wrote this feedback can edit it.")
    before = {"rating": item.rating, "would_rehire": item.would_rehire}
    for key, value in payload.model_dump().items():
        setattr(item, key, value)
    vendor = db.get(V2Vendor, item.vendor_id)
    record_vendor_audit(db, actor, vendor, "vendor_feedback_updated", "Feedback updated", before,
                        {"feedback_id": str(item.id), "rating": item.rating, "would_rehire": item.would_rehire})
    db.commit()
    db.refresh(item)
    return feedback_response(db, item)


@router.delete("/feedback/{feedback_id}")
def delete_feedback(feedback_id: uuid.UUID, actor: User = Depends(current_user), db: Session = Depends(get_db)):
    item = db.get(V2VendorProjectFeedback, feedback_id)
    if not item:
        raise HTTPException(404, "Feedback not found.")
    if item.author_user_id != actor.id and actor.role not in HISTORY_ADMIN_ROLES:
        raise HTTPException(403, "Only the author or an admin can remove this feedback.")
    vendor = db.get(V2Vendor, item.vendor_id)
    record_vendor_audit(db, actor, vendor, "vendor_feedback_deleted", "Feedback removed",
                        {"feedback_id": str(item.id), "project_id": str(item.project_id), "rating": item.rating}, None)
    db.delete(item)
    db.commit()
    return {"message": "Feedback removed."}


@router.post("/vendors/{vendor_id}/blacklist")
def blacklist_vendor(vendor_id: uuid.UUID, payload: VendorBlacklistIn, actor: User = Depends(require_roles(*BLACKLIST_ROLES)), db: Session = Depends(get_db)):
    """Blacklist a vendor (reason required): ends its current project and
    task work, and its sub-vendors', without messaging the vendor."""
    return VendorBlacklistService(db).blacklist(vendor_id, payload.reason, actor)


@router.post("/vendors/{vendor_id}/unblacklist")
def unblacklist_vendor(vendor_id: uuid.UUID, payload: VendorBlacklistIn, actor: User = Depends(require_roles(*UNBLACKLIST_ROLES)), db: Session = Depends(get_db)):
    """Admin only. Removes the blacklist; the vendor's ended project and
    task work is not restored."""
    return VendorBlacklistService(db).unblacklist(vendor_id, payload.reason, actor)


@router.put("/contractors/{vendor_id}")
def update_contractor(vendor_id: uuid.UUID, payload: ContractorProfileIn, actor: User = Depends(require_roles(*MANAGER_ROLES)), db: Session = Depends(get_db)):
    vendor = db.get(V2Vendor, vendor_id)
    if not vendor:
        raise HTTPException(404, "Contractor not found.")
    # Status is not edited here: the only status is the blacklist, set and
    # cleared through /vendors/{id}/blacklist and /unblacklist.
    requested_type = "sub_vendor" if payload.engagement_type == "exclusive_subcontractor" else payload.engagement_type
    if requested_type == "independent":
        raise HTTPException(422, "Independent sub-vendors are no longer supported. Select a parent vendor.")
    if requested_type not in {"main", "sub_vendor"}:
        raise HTTPException(400, "Invalid contractor engagement type.")
    if requested_type == "sub_vendor":
        vendor.parent_vendor_id = resolve_profile_parent(vendor, payload.parent_vendor_id, db)
    else:
        if db.scalar(select(V2Vendor.id).where(V2Vendor.parent_vendor_id == vendor.id)):
            raise HTTPException(409, "A linked sub-vendor cannot be converted into a main vendor.")
        vendor.parent_vendor_id = None

    vendor.name = payload.name.strip()
    vendor.engagement_type = requested_type
    vendor.email = payload.email or None
    vendor.address = payload.address or None
    vendor.gst_number = payload.gst_number or None
    vendor.notes = payload.notes or None
    if payload.sells_material is not None:
        vendor.sells_material = payload.sells_material
    set_vendor_capabilities(db, vendor.id, payload.category_ids)
    db.commit()
    return {"id": str(vendor.id)}


@router.post("/contacts")
def create_contact(payload: VendorContactIn, actor: User = Depends(require_roles(*MANAGER_ROLES)), db: Session = Depends(get_db)):
    vendor = db.get(V2Vendor, payload.vendor_id)
    if not vendor:
        raise HTTPException(404, "Contractor not found.")
    if payload.is_primary:
        db.query(V2VendorContact).filter(V2VendorContact.vendor_id == payload.vendor_id).update({V2VendorContact.is_primary: False})
    contact = V2VendorContact(**payload.model_dump())
    db.add(contact)
    db.flush()
    emit_vendor_contact_welcome(db, contact, vendor)
    db.commit()
    return {"id": str(contact.id)}


@router.post("/relationships")
def create_relationship(payload: ContractorRelationshipIn, actor: User = Depends(require_roles(*MANAGER_ROLES)), db: Session = Depends(get_db)):
    if payload.main_contractor_id == payload.subcontractor_id:
        raise HTTPException(400, "A vendor cannot be its own sub-vendor.")
    require_main_vendor(payload.main_contractor_id, db)
    sub_vendor = db.get(V2Vendor, payload.subcontractor_id)
    if not sub_vendor:
        raise HTTPException(404, "Sub-vendor not found.")
    if sub_vendor.parent_vendor_id:
        if sub_vendor.parent_vendor_id == payload.main_contractor_id:
            raise HTTPException(409, "This sub-vendor is already linked to the selected parent.")
        raise HTTPException(409, "This sub-vendor already belongs to another parent vendor.")
    if db.scalar(select(V2Vendor.id).where(V2Vendor.parent_vendor_id == sub_vendor.id)):
        raise HTTPException(409, "A vendor with its own sub-vendors cannot become a sub-vendor.")
    sub_vendor.parent_vendor_id = payload.main_contractor_id
    sub_vendor.engagement_type = "sub_vendor"
    record_vendor_audit(db, actor, sub_vendor, "vendor_parent_linked", "Sub-vendor linked to parent", None, {"parent_vendor_id": str(payload.main_contractor_id)})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This sub-vendor already has a parent vendor.")
    return {"id": str(sub_vendor.id)}


@router.delete("/relationships/{relationship_id}")
def delete_relationship(relationship_id: uuid.UUID, _: User = Depends(require_roles(*MANAGER_ROLES)), db: Session = Depends(get_db)):
    if not db.get(V2Vendor, relationship_id):
        raise HTTPException(404, "Vendor relationship not found.")
    raise HTTPException(409, "A sub-vendor cannot be made independent. Reassign it to another parent or mark it inactive.")
