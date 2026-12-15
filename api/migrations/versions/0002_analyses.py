"""What people upload: CVs, offers and the matches between them.

Revision ID: 0002
Revises: 0001

Three new, empty tables: nothing to lock, no backfill. A match points at the CV and the offer
*and their owner*, so the table itself refuses to join two people's data. Undoing it drops the
three tables and what they hold; the data is temporary by design (every row has an expiry date).
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

OWNER = "length(owner_id) BETWEEN 1 AND 128 AND btrim(owner_id) <> ''"


def _stamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "cvs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("pages", sa.SmallInteger(), nullable=True),
        sa.Column("scanned", sa.Boolean(), nullable=False),
        sa.Column("score", sa.SmallInteger(), nullable=False),
        sa.Column("report", postgresql.JSONB(), nullable=False),
        *_stamps(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cvs")),
        sa.UniqueConstraint("id", "owner_id", name="uq_cvs_id_of_an_owner"),
        sa.CheckConstraint(OWNER, name=op.f("ck_cvs_owner")),
        sa.CheckConstraint("language IN ('fr', 'en')", name=op.f("ck_cvs_language")),
        sa.CheckConstraint("score BETWEEN 0 AND 100", name=op.f("ck_cvs_score")),
        sa.CheckConstraint("pages IS NULL OR pages BETWEEN 1 AND 10", name=op.f("ck_cvs_pages")),
        sa.CheckConstraint("expires_at > created_at", name=op.f("ck_cvs_expires_after_creation")),
    )
    op.create_index("ix_cvs_owner_id", "cvs", ["owner_id"])
    op.create_index("ix_cvs_expires_at", "cvs", ["expires_at"])

    op.create_table(
        "offers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        *_stamps(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_offers")),
        sa.UniqueConstraint("id", "owner_id", name="uq_offers_id_of_an_owner"),
        sa.CheckConstraint(OWNER, name=op.f("ck_offers_owner")),
        sa.CheckConstraint("char_length(text) BETWEEN 50 AND 20000", name=op.f("ck_offers_text_length")),
        sa.CheckConstraint("expires_at > created_at", name=op.f("ck_offers_expires_after_creation")),
    )
    op.create_index("ix_offers_owner_id", "offers", ["owner_id"])
    op.create_index("ix_offers_expires_at", "offers", ["expires_at"])

    op.create_table(
        "matches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.Column("cv_id", sa.Uuid(), nullable=False),
        sa.Column("offer_id", sa.Uuid(), nullable=False),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column("score", sa.SmallInteger(), nullable=False),
        sa.Column("detail", postgresql.JSONB(), nullable=False),
        *_stamps(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_matches")),
        sa.ForeignKeyConstraint(
            ["cv_id", "owner_id"], ["cvs.id", "cvs.owner_id"],
            name=op.f("fk_matches_cv_id_cvs"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["offer_id", "owner_id"], ["offers.id", "offers.owner_id"],
            name=op.f("fk_matches_offer_id_offers"), ondelete="CASCADE",
        ),
        sa.CheckConstraint("language IN ('fr', 'en')", name=op.f("ck_matches_language")),
        sa.CheckConstraint("score BETWEEN 0 AND 100", name=op.f("ck_matches_score")),
        sa.CheckConstraint("expires_at > created_at", name=op.f("ck_matches_expires_after_creation")),
    )
    op.create_index("ix_matches_owner_id", "matches", ["owner_id"])
    op.create_index("ix_matches_cv_id", "matches", ["cv_id", "owner_id"])
    op.create_index("ix_matches_offer_id", "matches", ["offer_id", "owner_id"])
    op.create_index("ix_matches_expires_at", "matches", ["expires_at"])


def downgrade() -> None:
    op.drop_table("matches")
    op.drop_table("offers")
    op.drop_table("cvs")
