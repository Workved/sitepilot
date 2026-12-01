"""One-time "set your password" links sent in the WhatsApp welcome message.

Mirrors `supabase/migrations/202612010002_v2_account_setup_tokens.sql`.
Only the SHA-256 hash of a token is stored - see `app.services.account_setup`.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.project_models import V2_SCHEMA


class AccountSetupToken(Base):
    __tablename__ = "account_setup_tokens"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_v2_account_setup_tokens_token_hash"),
        Index("ix_v2_account_setup_tokens_user", "user_id"),
        {"schema": V2_SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
