"""Profile pictures: users.avatar.

Revision ID: 0025_user_avatar
Revises: 0024_active_channel_field

Holds either "preset:<key>" (one of the built-in illustrated avatars) or
"upload:<file name>" (a photo the person uploaded, stored in the evidence
bucket under avatars/<user id>/). NULL shows their initials.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0025_user_avatar"
down_revision: Union[str, None] = "0024_active_channel_field"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # IF NOT EXISTS: a local database may already have the column (added by
    # hand to preview the feature) without this revision recorded.
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar TEXT")


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS avatar")
