"""The applications an account follows, and the history of their statuses.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

OWNER = "length(owner_id) BETWEEN 1 AND 128 AND btrim(owner_id) <> ''"
STATUS_LIST = "'to_apply', 'sent', 'followed_up', 'interview', 'offer', 'rejected', 'abandoned'"


def text_column(name: str, default: str | None = None) -> sa.Column:
    return sa.Column(name, sa.Text(), server_default=default, nullable=False)


def upgrade() -> None:
    op.create_unique_constraint("uq_matches_id_of_an_owner", "matches", ["id", "owner_id"])
    op.create_table(
        "applications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.Column("company", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        text_column("location", ""),
        text_column("url", ""),
        text_column("status", "to_apply"),
        sa.Column("applied_on", sa.Date(), nullable=True),
        text_column("next_action", ""),
        sa.Column("next_action_on", sa.Date(), nullable=True),
        text_column("notes", ""),
        text_column("offer_text", ""),
        sa.Column("match_id", sa.Uuid(), nullable=True),
        sa.Column("match_score", sa.SmallInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_applications")),
        # PostgreSQL 15+: when the comparison goes, only the link is emptied, not the owner.
        sa.ForeignKeyConstraint(
            ["match_id", "owner_id"], ["matches.id", "matches.owner_id"],
            name=op.f("fk_applications_match_id_matches"), ondelete="SET NULL (match_id)",
        ),
        sa.CheckConstraint(OWNER, name=op.f("ck_applications_owner")),
        sa.CheckConstraint(f"status IN ({STATUS_LIST})", name=op.f("ck_applications_status")),
        sa.CheckConstraint("char_length(company) BETWEEN 1 AND 200", name=op.f("ck_applications_company_length")),
        sa.CheckConstraint("char_length(title) BETWEEN 1 AND 200", name=op.f("ck_applications_title_length")),
        sa.CheckConstraint("char_length(location) <= 200", name=op.f("ck_applications_location_length")),
        sa.CheckConstraint("char_length(url) <= 2000", name=op.f("ck_applications_url_length")),
        sa.CheckConstraint("char_length(next_action) <= 200", name=op.f("ck_applications_next_action_length")),
        sa.CheckConstraint("char_length(notes) <= 5000", name=op.f("ck_applications_notes_length")),
        sa.CheckConstraint("char_length(offer_text) <= 20000", name=op.f("ck_applications_offer_text_length")),
        sa.CheckConstraint("match_score BETWEEN 0 AND 100", name=op.f("ck_applications_match_score")),
    )
    op.create_index("ix_applications_owner_id", "applications", ["owner_id", "updated_at"])
    op.create_index("ix_applications_match_id", "applications", ["match_id", "owner_id"])
    op.create_table(
        "application_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("from_status", sa.Text(), nullable=True),
        sa.Column("to_status", sa.Text(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_application_events")),
        sa.ForeignKeyConstraint(
            ["application_id"], ["applications.id"],
            name=op.f("fk_application_events_application_id_applications"), ondelete="CASCADE",
        ),
        sa.CheckConstraint(f"to_status IN ({STATUS_LIST})", name=op.f("ck_application_events_to_status")),
        sa.CheckConstraint(f"from_status IN ({STATUS_LIST})", name=op.f("ck_application_events_from_status")),
    )
    op.create_index("ix_application_events_application_id", "application_events", ["application_id", "at"])


def downgrade() -> None:
    op.drop_table("application_events")
    op.drop_table("applications")
    op.drop_constraint("uq_matches_id_of_an_owner", "matches", type_="unique")
