"""The CVs written in the app.

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

OWNER = "length(owner_id) BETWEEN 1 AND 128 AND btrim(owner_id) <> ''"


def upgrade() -> None:
    op.create_table(
        "resumes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column("country", sa.Text(), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resumes")),
        sa.CheckConstraint(OWNER, name=op.f("ck_resumes_owner")),
        sa.CheckConstraint("char_length(name) BETWEEN 1 AND 120", name=op.f("ck_resumes_name_length")),
        sa.CheckConstraint("language IN ('fr', 'en')", name=op.f("ck_resumes_language")),
        sa.CheckConstraint("country IN ('fr', 'ca', 'uk')", name=op.f("ck_resumes_country")),
        sa.CheckConstraint("version >= 1", name=op.f("ck_resumes_version")),
    )
    op.create_index("ix_resumes_owner_id", "resumes", ["owner_id", "updated_at"])


def downgrade() -> None:
    op.drop_index("ix_resumes_owner_id", table_name="resumes")
    op.drop_table("resumes")
