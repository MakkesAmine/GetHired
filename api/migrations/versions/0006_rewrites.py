"""The proposals for the weak lines of a CV, and the count of the calls to the writing model.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

OWNER = "length(owner_id) BETWEEN 1 AND 128 AND btrim(owner_id) <> ''"


def upgrade() -> None:
    op.create_table(
        "rewrites",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.Column("cv_id", sa.Uuid(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("lines", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["cv_id", "owner_id"], ["cvs.id", "cvs.owner_id"],
                                name=op.f("fk_rewrites_cv_id_cvs"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rewrites")),
        sa.UniqueConstraint("cv_id", name=op.f("uq_rewrites_cv_id")),
        sa.CheckConstraint(OWNER, name=op.f("ck_rewrites_owner")),
    )
    op.create_index("ix_rewrites_owner_id", "rewrites", ["owner_id"])
    op.create_table(
        "llm_usage",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.Column("feature", sa.Text(), nullable=False),
        sa.Column("uses", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("day", "owner_id", "feature", name=op.f("pk_llm_usage")),
        sa.CheckConstraint(OWNER, name=op.f("ck_llm_usage_owner")),
        sa.CheckConstraint("uses >= 0", name=op.f("ck_llm_usage_uses")),
    )
    op.create_index("ix_llm_usage_owner_id", "llm_usage", ["owner_id"])
    op.create_table(
        "llm_usage_days",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("requests", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("day", "model", name=op.f("pk_llm_usage_days")),
        sa.CheckConstraint("requests >= 0", name=op.f("ck_llm_usage_days_requests")),
    )


def downgrade() -> None:
    op.drop_table("llm_usage_days")
    op.drop_index("ix_llm_usage_owner_id", table_name="llm_usage")
    op.drop_table("llm_usage")
    op.drop_index("ix_rewrites_owner_id", table_name="rewrites")
    op.drop_table("rewrites")
