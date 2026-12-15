"""The question bank in PostgreSQL: the same four operations as the file (core/quiz/bank.py).

Each operation is one short transaction, so several writers can use the bank at once. Two quizzes
that write for the same skill and level at the same moment may both add a question: the level then
holds one or two more than wanted, which does no harm.
"""

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Engine

from api.db.models import QuestionRow
from core.quiz.bank import MadeBy
from core.quiz.questions import PROMPT_VERSION, Question

TABLE = QuestionRow.__table__


def _question(row) -> Question:
    return Question(
        skill_key=row.skill_key,
        language=row.language,
        difficulty=row.level,
        stem=row.stem,
        choices=tuple(row.choices),
        answers=tuple(row.answers),
        explanation=row.explanation,
    )


class PostgresQuestionBank:
    def __init__(self, engine: Engine, prompt_version: int = PROMPT_VERSION):
        self.engine = engine
        self.prompt_version = prompt_version

    def _of(self, skill_key: str, language: str):
        """The conditions that pick the questions of a skill and a language, for this prompt."""
        return (
            TABLE.c.skill_key == skill_key,
            TABLE.c.language == language,
            TABLE.c.prompt_version == self.prompt_version,
        )

    def find(self, skill_key: str, language: str, difficulty: int) -> list[Question]:
        """The questions that can be served at this level: the reported ones are left out."""
        query = (
            select(TABLE)
            .where(*self._of(skill_key, language), TABLE.c.level == difficulty)
            .where(TABLE.c.status == "active")
            .order_by(TABLE.c.created_at, TABLE.c.id)
        )
        with self.engine.connect() as connection:
            return [_question(row) for row in connection.execute(query)]

    def asked(self, skill_key: str, language: str) -> list[tuple[str, str]]:
        """Every question ever written for the skill, reported ones too, with its writer's answer."""
        query = (
            select(TABLE.c.stem, TABLE.c.choices, TABLE.c.answers)
            .where(*self._of(skill_key, language))
            .order_by(TABLE.c.created_at, TABLE.c.id)
        )
        with self.engine.connect() as connection:
            return [(stem, choices[answers[0]]) for stem, choices, answers in connection.execute(query)]

    def add(self, question: Question, made_by: MadeBy | None = None) -> None:
        """Adds a question; the same question added twice is kept once."""
        made_by = made_by or MadeBy(None, None, None)
        insertion = (
            insert(TABLE)
            .values(
                skill_key=question.skill_key,
                language=question.language,
                level=question.difficulty,
                prompt_version=self.prompt_version,
                stem=question.stem,
                choices=list(question.choices),
                answers=list(question.answers),
                explanation=question.explanation,
                writer_model=made_by.writer,
                checker_model=made_by.checker,
                second_reader_model=made_by.second_reader,
            )
            .on_conflict_do_nothing(constraint="uq_questions_stem_of_a_skill")
        )
        with self.engine.begin() as connection:
            connection.execute(insertion)

    def report(self, question: Question) -> None:
        """A person found the question wrong: it is never served again. The first report counts."""
        reporting = (
            update(TABLE)
            .where(*self._of(question.skill_key, question.language))
            .where(TABLE.c.stem == question.stem, TABLE.c.status == "active")
            .values(status="reported", reported_at=func.now())
        )
        with self.engine.begin() as connection:
            connection.execute(reporting)
