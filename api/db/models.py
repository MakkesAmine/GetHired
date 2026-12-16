"""The tables. The database refuses what the program would never write: the rules below are
constraints of the table, not only checks of the code, so a script, a tool or a later version of
the program cannot break them.

`cvs`, `offers` and `matches` hold what a person uploaded and what was found in it, for a while:
every row has its owner and an expiry date, and a row that has expired is not served any more. The
file of a CV is never kept; only its text, with the personal data masked.

`questions` is the bank of the quiz. It holds questions about skills and nothing about anyone.
A question that a person reported stays in the table with the status "reported": it is never
served again, but it still counts as asked, so the writer does not produce it a second time.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    MetaData,
    SmallInteger,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from api.db.ids import uuid7

# Every constraint gets a name that says what it is: errors and migrations then name it too.
NAMING = {
    "pk": "pk_%(table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


class QuestionRow(Base):
    __tablename__ = "questions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    # An ESCO skill or a tool ("tool:docker"): a reference of the program, not a table.
    skill_key: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(Text)
    level: Mapped[int] = mapped_column(SmallInteger)  # 1 basic, 2 practical, 3 advanced
    prompt_version: Mapped[int] = mapped_column(SmallInteger)  # a new prompt, a new set
    stem: Mapped[str] = mapped_column(Text)
    choices: Mapped[list[str]] = mapped_column(ARRAY(Text))
    answers: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))  # the writer's answer first
    explanation: Mapped[str] = mapped_column(Text)
    # Empty when not known (a question imported from the file bank, a model without a name);
    # the second reader only looks at the advanced level.
    writer_model: Mapped[str | None] = mapped_column(Text)
    checker_model: Mapped[str | None] = mapped_column(Text)
    second_reader_model: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint(
            "skill_key", "language", "prompt_version", "stem", name="uq_questions_stem_of_a_skill"
        ),
        CheckConstraint("language IN ('fr', 'en')", name="language"),
        CheckConstraint("level BETWEEN 1 AND 3", name="level"),
        CheckConstraint("prompt_version > 0", name="prompt_version"),
        CheckConstraint("btrim(skill_key) <> ''", name="skill_key"),
        CheckConstraint("btrim(stem) <> ''", name="stem"),
        CheckConstraint("btrim(explanation) <> ''", name="explanation"),
        CheckConstraint(
            "cardinality(choices) = 4 AND array_position(choices, NULL) IS NULL",
            name="four_choices",
        ),
        CheckConstraint(
            "cardinality(answers) BETWEEN 1 AND 2"
            " AND answers <@ ARRAY[0, 1, 2, 3]::smallint[]"
            " AND (cardinality(answers) = 1 OR answers[1] <> answers[2])",
            name="answers",
        ),
        CheckConstraint("status IN ('active', 'reported')", name="status"),
        CheckConstraint("(status = 'reported') = (reported_at IS NOT NULL)", name="reported_stamp"),
        # What `find` asks: the questions that can be served in a skill, a language and a level.
        Index(
            "ix_questions_cell_active",
            "skill_key",
            "language",
            "prompt_version",
            "level",
            postgresql_where=text("status = 'active'"),
        ),
    )


OWNER = "length(owner_id) BETWEEN 1 AND 128 AND btrim(owner_id) <> ''"


class CvRow(Base):
    __tablename__ = "cvs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    owner_id: Mapped[str] = mapped_column(Text)  # whoever the interface's token names
    language: Mapped[str] = mapped_column(Text)  # the language of the advice that was given
    text: Mapped[str] = mapped_column(Text)  # name, e-mail, phone and address masked
    pages: Mapped[int | None] = mapped_column(SmallInteger)  # a Word file has none
    scanned: Mapped[bool] = mapped_column(Boolean)  # the file was a picture: nothing to read
    score: Mapped[int] = mapped_column(SmallInteger)
    report: Mapped[dict] = mapped_column(JSONB)  # what the screen shows: categories, advice...
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        # A match must be able to point at (id, owner): its CV and its offer are the same person's.
        UniqueConstraint("id", "owner_id", name="uq_cvs_id_of_an_owner"),
        CheckConstraint(OWNER, name="owner"),
        CheckConstraint("language IN ('fr', 'en')", name="language"),
        CheckConstraint("score BETWEEN 0 AND 100", name="score"),
        CheckConstraint("pages IS NULL OR pages BETWEEN 1 AND 10", name="pages"),
        CheckConstraint("expires_at > created_at", name="expires_after_creation"),
        Index("ix_cvs_owner_id", "owner_id"),
        Index("ix_cvs_expires_at", "expires_at"),
    )


class OfferRow(Base):
    __tablename__ = "offers"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    owner_id: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("id", "owner_id", name="uq_offers_id_of_an_owner"),
        CheckConstraint(OWNER, name="owner"),
        CheckConstraint("char_length(text) BETWEEN 50 AND 20000", name="text_length"),
        CheckConstraint("expires_at > created_at", name="expires_after_creation"),
        Index("ix_offers_owner_id", "owner_id"),
        Index("ix_offers_expires_at", "expires_at"),
    )


class MatchRow(Base):
    __tablename__ = "matches"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    owner_id: Mapped[str] = mapped_column(Text)
    cv_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    offer_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    language: Mapped[str] = mapped_column(Text)
    score: Mapped[int] = mapped_column(SmallInteger)
    detail: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        # The owner is part of both links: the table itself refuses a match between two people.
        ForeignKeyConstraint(["cv_id", "owner_id"], ["cvs.id", "cvs.owner_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["offer_id", "owner_id"], ["offers.id", "offers.owner_id"], ondelete="CASCADE"
        ),
        CheckConstraint("language IN ('fr', 'en')", name="language"),
        CheckConstraint("score BETWEEN 0 AND 100", name="score"),
        CheckConstraint("expires_at > created_at", name="expires_after_creation"),
        Index("ix_matches_owner_id", "owner_id"),
        Index("ix_matches_cv_id", "cv_id", "owner_id"),
        Index("ix_matches_offer_id", "offer_id", "owner_id"),
        Index("ix_matches_expires_at", "expires_at"),
    )


class QuizRow(Base):
    __tablename__ = "quizzes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    owner_id: Mapped[str] = mapped_column(Text)
    cv_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    offer_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    language: Mapped[str] = mapped_column(Text)
    # preparing: questions are being written; ready: all that could be written are there;
    # failed: nothing can be asked (see `failure`).
    status: Mapped[str] = mapped_column(Text, server_default="preparing")
    failure: Mapped[str | None] = mapped_column(Text)
    quota_reached: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    skill_keys: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    skill_titles: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    planned_count: Mapped[int | None] = mapped_column(SmallInteger)  # None until the skills are chosen
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        # A quiz points at its CV and its offer *and their owner*, like a match.
        ForeignKeyConstraint(["cv_id", "owner_id"], ["cvs.id", "cvs.owner_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["offer_id", "owner_id"], ["offers.id", "offers.owner_id"], ondelete="CASCADE"
        ),
        CheckConstraint(OWNER, name="owner"),
        CheckConstraint("language IN ('fr', 'en')", name="language"),
        CheckConstraint("status IN ('preparing', 'ready', 'failed')", name="status"),
        CheckConstraint("failure IN ('no_skill', 'nothing_prepared')", name="failure"),
        CheckConstraint("(status = 'failed') = (failure IS NOT NULL)", name="failed_has_a_reason"),
        CheckConstraint("planned_count IS NULL OR planned_count BETWEEN 0 AND 12", name="planned_count"),
        CheckConstraint(
            "cardinality(skill_keys) = cardinality(skill_titles) AND cardinality(skill_keys) <= 4",
            name="skills",
        ),
        CheckConstraint("finished_at IS NULL OR status = 'ready'", name="finished_when_ready"),
        CheckConstraint("expires_at > created_at", name="expires_after_creation"),
        # One quiz at a time for a CV, an offer and a language: the database decides between two
        # requests that arrive together.
        Index(
            "uq_quizzes_one_active",
            "owner_id",
            "cv_id",
            "offer_id",
            "language",
            unique=True,
            postgresql_where=text("finished_at IS NULL AND status <> 'failed'"),
        ),
        Index("ix_quizzes_owner_id", "owner_id"),
        Index("ix_quizzes_cv_id", "cv_id", "owner_id"),
        Index("ix_quizzes_offer_id", "offer_id", "owner_id"),
        Index("ix_quizzes_expires_at", "expires_at"),
    )


class QuizItemRow(Base):
    """A copy of a question as it was asked, so the quiz does not change if the bank does."""

    __tablename__ = "quiz_items"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    quiz_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    position: Mapped[int] = mapped_column(SmallInteger)
    skill_key: Mapped[str] = mapped_column(Text)
    skill_title: Mapped[str] = mapped_column(Text)
    level: Mapped[int] = mapped_column(SmallInteger)
    stem: Mapped[str] = mapped_column(Text)
    choices: Mapped[list[str]] = mapped_column(ARRAY(Text))
    answers: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))
    explanation: Mapped[str] = mapped_column(Text)
    shuffle: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))  # the choices, in the order shown
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    picked: Mapped[int | None] = mapped_column(SmallInteger)  # a position among the choices shown
    late: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))

    __table_args__ = (
        ForeignKeyConstraint(["quiz_id"], ["quizzes.id"], ondelete="CASCADE"),
        UniqueConstraint("quiz_id", "position", name="uq_quiz_items_place_in_a_quiz"),
        CheckConstraint("position BETWEEN 1 AND 12", name="position"),
        CheckConstraint("level BETWEEN 1 AND 3", name="level"),
        CheckConstraint("btrim(stem) <> '' AND btrim(explanation) <> ''", name="words"),
        CheckConstraint(
            "cardinality(choices) = 4 AND array_position(choices, NULL) IS NULL", name="four_choices"
        ),
        CheckConstraint(
            "cardinality(answers) BETWEEN 1 AND 2"
            " AND answers <@ ARRAY[0, 1, 2, 3]::smallint[]"
            " AND (cardinality(answers) = 1 OR answers[1] <> answers[2])",
            name="answers",
        ),
        # The four numbers 0 to 3, each once: all four within range, adding up to 6 and to 14
        # once squared, which only the four numbers 0 to 3 can do.
        CheckConstraint(
            "cardinality(shuffle) = 4 AND shuffle <@ ARRAY[0, 1, 2, 3]::smallint[]"
            " AND shuffle[1] + shuffle[2] + shuffle[3] + shuffle[4] = 6"
            " AND shuffle[1] * shuffle[1] + shuffle[2] * shuffle[2]"
            " + shuffle[3] * shuffle[3] + shuffle[4] * shuffle[4] = 14",
            name="shuffle",
        ),
        CheckConstraint("picked IS NULL OR picked BETWEEN 0 AND 3", name="picked"),
        CheckConstraint("picked IS NULL OR answered_at IS NOT NULL", name="picked_needs_an_answer"),
        CheckConstraint("answered_at IS NULL OR sent_at IS NOT NULL", name="answer_needs_sending"),
        CheckConstraint("NOT late OR answered_at IS NOT NULL", name="late_needs_an_answer"),
    )
