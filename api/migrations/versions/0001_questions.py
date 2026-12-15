"""The question bank.

Revision ID: 0001
Revises:

A new, empty table: nothing to lock, no backfill. Undoing it drops the table and the questions in
it, which cost model requests to write: do not undo it on a bank that is in use.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "questions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("skill_key", sa.Text(), nullable=False),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column("level", sa.SmallInteger(), nullable=False),
        sa.Column("prompt_version", sa.SmallInteger(), nullable=False),
        sa.Column("stem", sa.Text(), nullable=False),
        sa.Column("choices", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("answers", postgresql.ARRAY(sa.SmallInteger()), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("writer_model", sa.Text(), nullable=True),
        sa.Column("checker_model", sa.Text(), nullable=True),
        sa.Column("second_reader_model", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), server_default="active", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("reported_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_questions")),
        sa.UniqueConstraint(
            "skill_key", "language", "prompt_version", "stem", name="uq_questions_stem_of_a_skill"
        ),
        sa.CheckConstraint("language IN ('fr', 'en')", name=op.f("ck_questions_language")),
        sa.CheckConstraint("level BETWEEN 1 AND 3", name=op.f("ck_questions_level")),
        sa.CheckConstraint("prompt_version > 0", name=op.f("ck_questions_prompt_version")),
        sa.CheckConstraint("btrim(skill_key) <> ''", name=op.f("ck_questions_skill_key")),
        sa.CheckConstraint("btrim(stem) <> ''", name=op.f("ck_questions_stem")),
        sa.CheckConstraint("btrim(explanation) <> ''", name=op.f("ck_questions_explanation")),
        sa.CheckConstraint(
            "cardinality(choices) = 4 AND array_position(choices, NULL) IS NULL",
            name=op.f("ck_questions_four_choices"),
        ),
        sa.CheckConstraint(
            "cardinality(answers) BETWEEN 1 AND 2"
            " AND answers <@ ARRAY[0, 1, 2, 3]::smallint[]"
            " AND (cardinality(answers) = 1 OR answers[1] <> answers[2])",
            name=op.f("ck_questions_answers"),
        ),
        sa.CheckConstraint("status IN ('active', 'reported')", name=op.f("ck_questions_status")),
        sa.CheckConstraint(
            "(status = 'reported') = (reported_at IS NOT NULL)", name=op.f("ck_questions_reported_stamp")
        ),
    )
    op.create_index(
        "ix_questions_cell_active",
        "questions",
        ["skill_key", "language", "prompt_version", "level"],
        postgresql_where=sa.text("status = 'active'"),
    )


def downgrade() -> None:
    op.drop_index("ix_questions_cell_active", table_name="questions")
    op.drop_table("questions")
