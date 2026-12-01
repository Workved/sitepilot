"""The set-password page a new Project Manager or Supervisor opens from their
WhatsApp welcome message (`?view=account-setup&token=...`).

No sign-in: the one-time token is the credential (see
`app.services.account_setup`). The token travels in the request body, not
the path, so it stays out of access logs. Every unusable token gets the same
answer.
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes.users import _discard_identity, add_event, clean_password, set_login_password
from app.services.account_setup import find_usable, mark_used
from app.services.supabase_auth import SupabaseAuthError

router = APIRouter(prefix="/api/account-setup", tags=["account-setup"])

INVALID_LINK = "This link has expired or was already used. Ask your Admin to set a password for you, or sign in with Google."


class AccountSetupLookupIn(BaseModel):
    token: str = Field(max_length=200)


class AccountSetupCompleteIn(AccountSetupLookupIn):
    password: str


@router.post("/lookup")
def lookup(payload: AccountSetupLookupIn, db: Session = Depends(get_db)):
    found = find_usable(db, payload.token)
    if found is None:
        raise HTTPException(404, INVALID_LINK)
    _, user = found
    return {"name": user.name, "email": user.email}


@router.post("/complete")
def complete(payload: AccountSetupCompleteIn, db: Session = Depends(get_db)):
    found = find_usable(db, payload.token)
    if found is None:
        raise HTTPException(404, INVALID_LINK)
    row, user = found
    password = clean_password(payload.password)
    created_identity_id = None
    try:
        created_identity_id = set_login_password(db, user, password)
        add_event(db, user, user, "PASSWORD_SET", "Password set by the person from their WhatsApp welcome link.")
        mark_used(row)
        db.commit()
    except SupabaseAuthError as exc:
        db.rollback()
        raise HTTPException(exc.status_code, exc.public_message) from exc
    except IntegrityError as exc:
        db.rollback()
        _discard_identity(created_identity_id)
        raise HTTPException(409, "This email's login is already linked to another SiteOps account.") from exc
    return {"email": user.email}
