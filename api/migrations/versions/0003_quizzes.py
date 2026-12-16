"""Quizzes and the questions asked in them.

Revision ID: 0003
Revises: 0002

Two new, empty tables. A quiz points at its CV and its offer *and their owner*, so the table
refuses to join two people's data; a partial unique index allows one running quiz per CV, offer and
language. Every row goes when its CV or offer goes. Undoing this drops both tables and what they
hold; the data is temporary by design.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

OWNER = "length(owner_id) BETWEEN 1 AND 128 AND btrim(owner_id) <> ''"


def upgrade() -> None:
    op.create_table(
        "quizzes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.Column("cv_id", sa.Uuid(), nullable=False),
        sa.Column("offer_id", sa.Uuid(), nullable=False),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default="preparing", nullable=False),
        sa.Column("failure", sa.Text(), nullable=True),
        sa.Column("quota_reached", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("skill_keys", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False),
        sa.Column("skill_titles", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False),
        sa.Column("planned_count", sa.SmallInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quizzes")),
        sa.ForeignKeyConstraint(
            ["cv_id", "owner_id"], ["cvs.id", "cvs.owner_id"],
            name=op.f("fk_quizzes_cv_id_cvs"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["offer_id", "owner_id"], ["offers.id", "offers.owner_id"],
            name=op.f("fk_quizzes_offer_id_offers"), ondelete="CASCADE",
        ),
        sa.CheckConstraint(OWNER, name=op.f("ck_quizzes_owner")),
        sa.CheckConstraint("language IN ('fr', 'en')", name=op.f("ck_quizzes_language")),
        sa.CheckConstraint("status IN ('preparing', 'ready', 'failed')", name=op.f("ck_quizzes_status")),
        sa.CheckConstraint("failure IN ('no_skill', 'nothing_prepared')", name=op.f("ck_quizzes_failure")),
        sa.CheckConstraint("(status = 'failed') = (failure IS NOT NULL)", name=op.f("ck_quizzes_failed_has_a_reason")),
        sa.CheckConstraint("planned_count IS NULL OR planned_count BETWEEN 0 AND 12", name=op.f("ck_quizzes_planned_count")),
        sa.CheckConstraint(
            "cardinality(skill_keys) = cardinality(skill_titles) AND cardinality(skill_keys) <= 4",
            name=op.f("ck_quizzes_skills"),
        ),
        sa.CheckConstraint("finished_at IS NULL OR status = 'ready'", name=op.f("ck_quizzes_finished_when_ready")),
        sa.CheckConstraint("expires_at > created_at", name=op.f("ck_quizzes_expires_after_creation")),
    )
    op.create_index(
        "uq_quizzes_one_active", "quizzes", ["owner_id", "cv_id", "offer_id", "language"],
        unique=True, postgresql_where=sa.text("finished_at IS NULL AND status <> 'failed'"),
    )
    op.create_index("ix_quizzes_owner_id", "quizzes", ["owner_id"])
    op.create_index("ix_quizzes_cv_id", "quizzes", ["cv_id", "owner_id"])
    op.create_index("ix_quizzes_offer_id", "quizzes", ["offer_id", "owner_id"])
    op.create_index("ix_quizzes_expires_at", "quizzes", ["expires_at"])

    op.create_table(
        "quiz_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("quiz_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("skill_key", sa.Text(), nullable=False),
        sa.Column("skill_title", sa.Text(), nullable=False),
        sa.Column("level", sa.SmallInteger(), nullable=False),
        sa.Column("stem", sa.Text(), nullable=False),
        sa.Column("choices", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("answers", postgresql.ARRAY(sa.SmallInteger()), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("shuffle", postgresql.ARRAY(sa.SmallInteger()), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("picked", sa.SmallInteger(), nullable=True),
        sa.Column("late", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quiz_items")),
        sa.ForeignKeyConstraint(["quiz_id"], ["quizzes.id"], name=op.f("fk_quiz_items_quiz_id_quizzes"), ondelete="CASCADE"),
        sa.UniqueConstraint("quiz_id", "position", name="uq_quiz_items_place_in_a_quiz"),
        sa.CheckConstraint("position BETWEEN 1 AND 12", name=op.f("ck_quiz_items_position")),
        sa.CheckConstraint("level BETWEEN 1 AND 3", name=op.f("ck_quiz_items_level")),
        sa.CheckConstraint("btrim(stem) <> '' AND btrim(explanation) <> ''", name=op.f("ck_quiz_items_words")),
        sa.CheckConstraint(
            "cardinality(choices) = 4 AND array_position(choices, NULL) IS NULL",
            name=op.f("ck_quiz_items_four_choices"),
        ),
        sa.CheckConstraint(
            "cardinality(answers) BETWEEN 1 AND 2"
            " AND answers <@ ARRAY[0, 1, 2, 3]::smallint[]"
            " AND (cardinality(answers) = 1 OR answers[1] <> answers[2])",
            name=op.f("ck_quiz_items_answers"),
        ),
        sa.CheckConstraint(
            "cardinality(shuffle) = 4 AND shuffle <@ ARRAY[0, 1, 2, 3]::smallint[]"
            " AND shuffle[1] + shuffle[2] + shuffle[3] + shuffle[4] = 6"
            " AND shuffle[1] * shuffle[1] + shuffle[2] * shuffle[2]"
            " + shuffle[3] * shuffle[3] + shuffle[4] * shuffle[4] = 14",
            name=op.f("ck_quiz_items_shuffle"),
        ),
        sa.CheckConstraint("picked IS NULL OR picked BETWEEN 0 AND 3", name=op.f("ck_quiz_items_picked")),
        sa.CheckConstraint("picked IS NULL OR answered_at IS NOT NULL", name=op.f("ck_quiz_items_picked_needs_an_answer")),
        sa.CheckConstraint("answered_at IS NULL OR sent_at IS NOT NULL", name=op.f("ck_quiz_items_answer_needs_sending")),
        sa.CheckConstraint("NOT late OR answered_at IS NOT NULL", name=op.f("ck_quiz_items_late_needs_an_answer")),
    )


def downgrade() -> None:
    op.drop_table("quiz_items")
    op.drop_table("quizzes")
