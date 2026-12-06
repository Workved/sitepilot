"""Vendor pictures: siteops_v2.vendors.avatar.

Revision ID: 0026_vendor_avatar
Revises: 0025_user_avatar

Same values as users.avatar ("preset:<key>", "upload:<file name>" or NULL).
Vendors never sign in, so staff set it for them; uploads live in the
evidence bucket under avatars/vendors/<vendor id>/.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0026_vendor_avatar"
down_revision: Union[str, None] = "0025_user_avatar"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE siteops_v2.vendors ADD COLUMN IF NOT EXISTS avatar TEXT")


def downgrade() -> None:
    op.execute("ALTER TABLE siteops_v2.vendors DROP COLUMN IF EXISTS avatar")
