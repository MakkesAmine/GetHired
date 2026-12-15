"""The question bank in PostgreSQL: same behaviour as the file, and a table that refuses bad rows.

The first group runs on both banks. The rest needs the server of `docker compose up -d --wait`
and is skipped without it (see conftest.py).
"""

import json
import random
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import insert, select, text
from sqlalchemy.exc import IntegrityError

from api.db.bank import PostgresQuestionBank
from api.db.migrate import downgrade, upgrade
from api.db.models import Base, QuestionRow
from core.quiz.bank import MadeBy, QuestionBank
from core.quiz.generate import Generator
from core.quiz.questions import PROMPT_VERSION, Question
from core.quiz.skills import Details


def question(**changes):
    values = {
        "skill_key": "esco:sql",
        "language": "en",
        "difficulty": 2,
        "stem": "Which clause filters rows after grouping?",
        "choices": ("HAVING", "WHERE", "ORDER BY", "LIMIT"),
        "answers": (0,),
        "explanation": "HAVING filters groups, WHERE filters rows before grouping.",
    }
    return Question(**{**values, **changes})


@pytest.fixture(params=["file", "postgres"])
def bank(request, tmp_path):
    if request.param == "file":
        return QuestionBank(tmp_path / "bank.json")
    return PostgresQuestionBank(request.getfixturevalue("empty_engine"))


# What both banks do


def test_a_question_added_is_found_in_its_own_cell_only(bank):
    bank.add(question())

    assert bank.find("esco:sql", "en", 2) == [question()]
    assert bank.find("esco:sql", "fr", 2) == []
    assert bank.find("esco:sql", "en", 1) == []
    assert bank.find("esco:python", "en", 2) == []


def test_the_writers_answer_comes_first_when_two_are_accepted(bank):
    bank.add(question(answers=(2, 0)))

    assert bank.find("esco:sql", "en", 2)[0].answers == (2, 0)
    assert bank.asked("esco:sql", "en") == [(question().stem, "ORDER BY")]


def test_the_questions_asked_come_in_the_order_they_were_added(bank):
    bank.add(question(stem="First question about grouping rows?"))
    bank.add(question(stem="Second question about grouping rows?", difficulty=3))

    assert [stem for stem, _ in bank.asked("esco:sql", "en")] == [
        "First question about grouping rows?",
        "Second question about grouping rows?",
    ]


def test_a_reported_question_is_no_longer_served_but_still_counts_as_asked(bank):
    bank.add(question())

    bank.report(question())

    assert bank.find("esco:sql", "en", 2) == []
    assert bank.asked("esco:sql", "en") == [(question().stem, "HAVING")]


def test_a_report_touches_only_the_skill_and_language_of_the_question(bank):
    bank.add(question())
    bank.add(question(skill_key="esco:python"))
    bank.add(question(language="fr"))

    bank.report(question())

    assert bank.find("esco:python", "en", 2) != [] and bank.find("esco:sql", "fr", 2) != []


# What only the database bank does


def rows(engine):
    with engine.connect() as connection:
        return connection.execute(select(QuestionRow.__table__)).mappings().all()


def test_the_same_question_added_twice_is_stored_once(empty_engine):
    bank = PostgresQuestionBank(empty_engine)

    bank.add(question())
    bank.add(question())

    assert len(rows(empty_engine)) == 1


def test_questions_of_another_prompt_are_another_bank(empty_engine):
    PostgresQuestionBank(empty_engine, prompt_version=PROMPT_VERSION).add(question())
    newer = PostgresQuestionBank(empty_engine, prompt_version=PROMPT_VERSION + 1)

    assert newer.find("esco:sql", "en", 2) == [] and newer.asked("esco:sql", "en") == []


def test_the_models_that_made_a_question_are_kept_with_it(empty_engine):
    bank = PostgresQuestionBank(empty_engine)

    bank.add(question(), MadeBy("groq/writer", "groq/checker", "groq/second"))

    row = rows(empty_engine)[0]
    assert (row["writer_model"], row["checker_model"], row["second_reader_model"]) == (
        "groq/writer",
        "groq/checker",
        "groq/second",
    )


def test_a_question_without_known_models_leaves_those_columns_empty(empty_engine):
    PostgresQuestionBank(empty_engine).add(question())

    row = rows(empty_engine)[0]
    assert (row["writer_model"], row["checker_model"], row["second_reader_model"]) == (None,) * 3


def test_a_question_has_a_time_ordered_id_and_a_creation_time(empty_engine):
    PostgresQuestionBank(empty_engine).add(question())

    row = rows(empty_engine)[0]
    assert row["id"].version == 7
    assert isinstance(row["created_at"], datetime) and row["created_at"].tzinfo is not None
    assert (row["status"], row["reported_at"]) == ("active", None)


def test_a_report_is_stamped_once(empty_engine):
    bank = PostgresQuestionBank(empty_engine)
    bank.add(question())

    bank.report(question())
    first = rows(empty_engine)[0]["reported_at"]
    bank.report(question())

    row = rows(empty_engine)[0]
    assert (row["status"], row["reported_at"]) == ("reported", first)
    assert first is not None


def test_a_report_of_a_question_the_bank_does_not_have_changes_nothing(empty_engine):
    bank = PostgresQuestionBank(empty_engine)
    bank.add(question())

    bank.report(question(stem="A question nobody ever asked here?"))

    assert rows(empty_engine)[0]["status"] == "active"


def test_writers_at_the_same_time_lose_nothing(empty_engine):
    bank = PostgresQuestionBank(empty_engine)
    stems = [f"Question number {number} about grouping rows?" for number in range(12)]

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(lambda stem: bank.add(question(stem=stem)), stems))

    assert sorted(q.stem for q in bank.find("esco:sql", "en", 2)) == sorted(stems)


# The table refuses what the program would never write


def valid_row(**changes):
    row = {
        "skill_key": "esco:sql",
        "language": "en",
        "level": 2,
        "prompt_version": PROMPT_VERSION,
        "stem": "Which clause filters rows after grouping?",
        "choices": ["HAVING", "WHERE", "ORDER BY", "LIMIT"],
        "answers": [0],
        "explanation": "HAVING filters groups.",
    }
    return {**row, **changes}


def test_a_valid_row_is_accepted(empty_engine):
    with empty_engine.begin() as connection:
        connection.execute(insert(QuestionRow.__table__).values(**valid_row()))

    assert len(rows(empty_engine)) == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"choices": ["a", "b", "c"]},
        {"choices": ["a", "b", "c", "d", "e"]},
        {"choices": ["a", "b", "c", None]},
        {"language": "de"},
        {"level": 0},
        {"level": 4},
        {"prompt_version": 0},
        {"answers": []},
        {"answers": [0, 1, 2]},
        {"answers": [1, 1]},
        {"answers": [4]},
        {"answers": [-1]},
        {"status": "deleted"},
        {"status": "reported"},
        {"reported_at": datetime(2026, 12, 15)},
        {"stem": "  "},
        {"explanation": ""},
        {"skill_key": ""},
    ],
    ids=lambda changes: ", ".join(f"{k}={v}" for k, v in changes.items()),
)
def test_a_bad_row_is_refused_by_the_table_itself(empty_engine, changes):
    with pytest.raises(IntegrityError), empty_engine.begin() as connection:
        connection.execute(insert(QuestionRow.__table__).values(**valid_row(**changes)))


def test_the_same_stem_twice_in_a_skill_and_language_is_refused(empty_engine):
    with empty_engine.begin() as connection:
        connection.execute(insert(QuestionRow.__table__).values(**valid_row()))
    with pytest.raises(IntegrityError), empty_engine.begin() as connection:
        connection.execute(insert(QuestionRow.__table__).values(**valid_row(level=3)))


# The migration


def test_the_migration_builds_what_the_models_describe(engine):
    with engine.connect() as connection:
        differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)

    assert differences == []


def test_the_migration_can_be_undone_and_done_again(engine):
    try:
        downgrade(engine)
        with engine.connect() as connection:
            left = connection.execute(
                text("SELECT count(*) FROM information_schema.tables WHERE table_name = 'questions'")
            ).scalar()
        assert left == 0
    finally:
        upgrade(engine)

    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM questions")).scalar() == 0


# The quiz on this bank


def test_the_quiz_writes_into_the_database_and_then_reads_from_it(empty_engine):
    skill = Details("esco:sql", "knowledge", "SQL", "SQL", "A query language.", "Un langage.")
    written = {f"choice_{n}": c for n, c in zip("abcd", ("HAVING", "WHERE", "ORDER BY", "LIMIT"))}
    reply = json.dumps({"stem": "Which clause filters grouped rows?", **written, "answer": "a",
                        "explanation": "It does."})

    def write(prompt):
        return reply

    def solve(prompt):
        shown = re.search(r"^(\d)\. HAVING$", prompt, re.MULTILINE)[1]
        return json.dumps({"answer": int(shown), "unclear": False})

    def review(prompt):
        return '{"marked_is_correct": true, "other_correct": [], "explanation": ""}'

    write.model, review.model = "groq/writer", "groq/checker"
    bank = PostgresQuestionBank(empty_engine)

    first = Generator(write, solve, review, bank, random.Random(0))(skill, "en", 2)
    again = Generator(write, solve, review, bank, random.Random(0))(skill, "en", 2)

    assert not first.from_bank and again.from_bank and again.question == first.question
    assert rows(empty_engine)[0]["writer_model"] == "groq/writer"
    assert rows(empty_engine)[0]["checker_model"] == "groq/checker"
