"""The contact details of an account.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

OWNER = "length(owner_id) BETWEEN 1 AND 128 AND btrim(owner_id) <> ''"


def upgrade() -> None:
    op.create_table(
        "profiles",
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.Column("full_name", sa.Text(), server_default="", nullable=False),
        sa.Column("email", sa.Text(), server_default="", nullable=False),
        sa.Column("phone", sa.Text(), server_default="", nullable=False),
        sa.Column("city", sa.Text(), server_default="", nullable=False),
        sa.Column("links", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("owner_id", name=op.f("pk_profiles")),
        sa.CheckConstraint(OWNER, name=op.f("ck_profiles_owner")),
        sa.CheckConstraint("char_length(full_name) <= 200", name=op.f("ck_profiles_full_name_length")),
        sa.CheckConstraint("char_length(email) <= 254", name=op.f("ck_profiles_email_length")),
        sa.CheckConstraint("char_length(phone) <= 40", name=op.f("ck_profiles_phone_length")),
        sa.CheckConstraint("char_length(city) <= 120", name=op.f("ck_profiles_city_length")),
        sa.CheckConstraint("cardinality(links) <= 6", name=op.f("ck_profiles_links_count")),
    )


def downgrade() -> None:
    op.drop_table("profiles")
