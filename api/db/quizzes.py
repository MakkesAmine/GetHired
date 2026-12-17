"""Quizzes in PostgreSQL: who is taking which, which question was sent when, and what was answered.

Every read made for a person names the owner and leaves out what has expired. Each step of a quiz
is one statement that the database decides (the first sending fixes the time, the first answer
counts), so two requests arriving together cannot disagree.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Engine

from api.db.models import QuizItemRow, QuizRow
from core.quiz.questions import Question

QUIZ, ITEM = QuizRow.__table__, QuizItemRow.__table__
QUESTIONS_PER_SKILL = 3
ACTIVE = text("finished_at IS NULL AND status <> 'failed'")


@dataclass(frozen=True)
class StoredQuiz:
    id: uuid.UUID
    owner_id: str
    cv_id: uuid.UUID
    offer_id: uuid.UUID
    language: str
    status: str
    failure: str | None
    quota_reached: bool
    skill_keys: list[str]
    skill_titles: list[str]
    planned_count: int | None
    created_at: datetime
    expires_at: datetime
    finished_at: datetime | None


@dataclass(frozen=True)
class StoredItem:
    id: uuid.UUID
    quiz_id: uuid.UUID
    position: int
    skill_key: str
    skill_title: str
    level: int
    stem: str
    choices: list[str]
    answers: list[int]
    explanation: str
    shuffle: list[int]
    sent_at: datetime | None
    answered_at: datetime | None
    picked: int | None
    late: bool


def _columns(table, stored):
    return [table.c[name] for name in stored.__dataclass_fields__]


class Quizzes:
    def __init__(self, engine: Engine):
        self.engine = engine

    # Quizzes

    def create(self, owner_id, cv_id, offer_id, *, language: str, retention: timedelta):
        """(the quiz, whether it is new). A quiz still running for the same CV, offer and language
        is returned instead of a second one."""
        same = (QUIZ.c.owner_id == owner_id, QUIZ.c.cv_id == cv_id, QUIZ.c.offer_id == offer_id,
                QUIZ.c.language == language)
        insertion = (
            pg_insert(QUIZ)
            .values(owner_id=owner_id, cv_id=cv_id, offer_id=offer_id, language=language,
                    expires_at=func.now() + retention)
            .on_conflict_do_nothing(
                index_elements=["owner_id", "cv_id", "offer_id", "language"], index_where=ACTIVE
            )
            .returning(*_columns(QUIZ, StoredQuiz))
        )
        with self.engine.begin() as connection:
            connection.execute(delete(QUIZ).where(*same, QUIZ.c.expires_at <= func.now()))
            row = connection.execute(insertion).mappings().first()
            if row:
                return StoredQuiz(**row), True
            existing = connection.execute(
                select(*_columns(QUIZ, StoredQuiz)).where(
                    *same, QUIZ.c.finished_at.is_(None), QUIZ.c.status != "failed"
                )
            ).mappings().one()
        return StoredQuiz(**existing), False

    def get(self, owner_id: str, quiz_id: uuid.UUID) -> StoredQuiz | None:
        query = select(*_columns(QUIZ, StoredQuiz)).where(
            QUIZ.c.id == quiz_id, QUIZ.c.owner_id == owner_id, QUIZ.c.expires_at > func.now()
        )
        with self.engine.connect() as connection:
            row = connection.execute(query).mappings().first()
        return StoredQuiz(**row) if row else None

    def of_owner(self, owner_id: str) -> list[StoredQuiz]:
        query = (select(*_columns(QUIZ, StoredQuiz))
                 .where(QUIZ.c.owner_id == owner_id, QUIZ.c.expires_at > func.now())
                 .order_by(QUIZ.c.created_at, QUIZ.c.id))
        with self.engine.connect() as connection:
            return [StoredQuiz(**row) for row in connection.execute(query).mappings()]

    def get_any(self, quiz_id: uuid.UUID) -> StoredQuiz | None:
        """For the server's own worker, which has no owner to speak for."""
        query = select(*_columns(QUIZ, StoredQuiz)).where(QUIZ.c.id == quiz_id)
        with self.engine.connect() as connection:
            row = connection.execute(query).mappings().first()
        return StoredQuiz(**row) if row else None

    def preparing(self) -> list[uuid.UUID]:
        query = select(QUIZ.c.id).where(QUIZ.c.status == "preparing", QUIZ.c.expires_at > func.now())
        with self.engine.connect() as connection:
            return [row[0] for row in connection.execute(query.order_by(QUIZ.c.created_at, QUIZ.c.id))]

    def plan(self, quiz_id: uuid.UUID, skills: list[tuple[str, str]]) -> None:
        """The skills the quiz will ask about, as (key, title)."""
        change = update(QUIZ).where(QUIZ.c.id == quiz_id).values(
            skill_keys=[key for key, _ in skills],
            skill_titles=[title for _, title in skills],
            planned_count=len(skills) * QUESTIONS_PER_SKILL,
        )
        with self.engine.begin() as connection:
            connection.execute(change)

    def finish_preparation(self, quiz_id, *, status: str, failure=None, quota_reached=False) -> None:
        change = update(QUIZ).where(QUIZ.c.id == quiz_id).values(
            status=status, failure=failure, quota_reached=quota_reached
        )
        with self.engine.begin() as connection:
            connection.execute(change)

    def mark_finished(self, quiz_id: uuid.UUID, at: datetime) -> None:
        """Everything is answered and nothing more is coming. Said once: the first time counts."""
        change = (
            update(QUIZ)
            .where(QUIZ.c.id == quiz_id, QUIZ.c.status == "ready", QUIZ.c.finished_at.is_(None))
            .values(finished_at=at)
        )
        with self.engine.begin() as connection:
            connection.execute(change)

    # Questions of a quiz

    def add_item(self, quiz_id, *, skill_title: str, question: Question, shuffle: list[int]) -> StoredItem:
        with self.engine.begin() as connection:
            position = connection.execute(
                select(func.coalesce(func.max(ITEM.c.position), 0) + 1).where(ITEM.c.quiz_id == quiz_id)
            ).scalar()
            row = connection.execute(
                insert(ITEM)
                .values(quiz_id=quiz_id, position=position, skill_key=question.skill_key,
                        skill_title=skill_title, level=question.difficulty, stem=question.stem,
                        choices=list(question.choices), answers=list(question.answers),
                        explanation=question.explanation, shuffle=shuffle)
                .returning(*_columns(ITEM, StoredItem))
            ).mappings().one()
        return StoredItem(**row)

    def items(self, quiz_id: uuid.UUID) -> list[StoredItem]:
        query = select(*_columns(ITEM, StoredItem)).where(ITEM.c.quiz_id == quiz_id).order_by(ITEM.c.position)
        with self.engine.connect() as connection:
            return [StoredItem(**row) for row in connection.execute(query).mappings()]

    def mark_sent(self, item_id: uuid.UUID, at: datetime) -> StoredItem:
        """The time of a question starts the first time it is sent, and never starts again."""
        change = (
            update(ITEM).where(ITEM.c.id == item_id)
            .values(sent_at=func.coalesce(ITEM.c.sent_at, at))
            .returning(*_columns(ITEM, StoredItem))
        )
        with self.engine.begin() as connection:
            return StoredItem(**connection.execute(change).mappings().one())

    def record_answer(self, item_id, *, picked: int | None, answered_at: datetime, late: bool):
        """(the question, whether this answer is the one that counts): the first one is."""
        change = (
            update(ITEM).where(ITEM.c.id == item_id, ITEM.c.answered_at.is_(None))
            .values(picked=picked, answered_at=answered_at, late=late)
            .returning(*_columns(ITEM, StoredItem))
        )
        with self.engine.begin() as connection:
            row = connection.execute(change).mappings().first()
            if row:
                return StoredItem(**row), True
            row = connection.execute(
                select(*_columns(ITEM, StoredItem)).where(ITEM.c.id == item_id)
            ).mappings().one()
        return StoredItem(**row), False
