"""One-time "set your password" links for the WhatsApp welcome message.

A new Project Manager or Supervisor gets a welcome message with a button that
opens `<frontend>/?view=account-setup&token=<token>`, where they choose their
own password. The token:

- is minted at send time (`MessageDispatchService`), never at invite time, so
  it is not in the outbox payload, which is kept permanently;
- is stored only as a SHA-256 hash;
- works once, for `TOKEN_TTL`, and only for an active account;
- replaces any unused older token for the same person (a retried send gives
  them a fresh link and the earlier one stops working).
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.account_setup_models import AccountSetupToken
from app.models import User, UserRole

TOKEN_TTL = timedelta(days=7)

# Roles whose welcome message carries the set-password link. Vendors never
# get one (they have no SiteOps login); other staff get the plain welcome.
SETUP_LINK_ROLES = frozenset({UserRole.project_manager, UserRole.supervisor})


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime) -> datetime:
    # SQLite (tests) hands back naive datetimes for timezone=True columns.
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def mint_token(db: Session, user_id: uuid.UUID) -> str:
    """Creates a fresh token for `user_id`, revoking their unused ones, and
    returns the raw token. The caller sends it and must not store it."""
    db.execute(delete(AccountSetupToken).where(
        AccountSetupToken.user_id == user_id,
        AccountSetupToken.used_at.is_(None),
    ))
    token = secrets.token_urlsafe(32)
    db.add(AccountSetupToken(user_id=user_id, token_hash=_hash(token), expires_at=_now() + TOKEN_TTL))
    db.flush()
    return token


def find_usable(db: Session, token: str | None) -> tuple[AccountSetupToken, User] | None:
    """The token row and its user when `token` can still be used, else None.
    Every failure looks the same to the caller, so a guess learns nothing."""
    if not token or len(token) > 200:
        return None
    row = db.scalar(select(AccountSetupToken).where(AccountSetupToken.token_hash == _hash(token)))
    if row is None or row.used_at is not None or _aware(row.expires_at) <= _now():
        return None
    user = db.get(User, row.user_id)
    if user is None or not user.active:
        return None
    return row, user


def mark_used(row: AccountSetupToken) -> None:
    row.used_at = _now()
