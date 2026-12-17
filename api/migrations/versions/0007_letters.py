"""The cover letters an account keeps.

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

OWNER = "length(owner_id) BETWEEN 1 AND 128 AND btrim(owner_id) <> ''"


def upgrade() -> None:
    op.create_table(
        "letters",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.Column("company", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column("tone", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("checks", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("removed", sa.SmallInteger(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_letters")),
        sa.CheckConstraint(OWNER, name=op.f("ck_letters_owner")),
        sa.CheckConstraint("char_length(company) BETWEEN 1 AND 200", name=op.f("ck_letters_company_length")),
        sa.CheckConstraint("char_length(title) BETWEEN 1 AND 200", name=op.f("ck_letters_title_length")),
        sa.CheckConstraint("language IN ('fr', 'en')", name=op.f("ck_letters_language")),
        sa.CheckConstraint("tone IN ('formal', 'warm')", name=op.f("ck_letters_tone")),
        sa.CheckConstraint("char_length(body) BETWEEN 1 AND 6000", name=op.f("ck_letters_body_length")),
    )
    op.create_index("ix_letters_owner_id", "letters", ["owner_id", "updated_at"])


def downgrade() -> None:
    op.drop_index("ix_letters_owner_id", table_name="letters")
    op.drop_table("letters")
