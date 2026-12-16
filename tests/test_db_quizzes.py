"""Quizzes and their questions in PostgreSQL: one active quiz per CV, offer and language, a copy of
each question, and tables that refuse what the program would never write. Needs the server of
`docker compose up -d --wait`."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import insert, text
from sqlalchemy.exc import IntegrityError

from api.db.analyses import Analyses
from api.db.models import QuizItemRow, QuizRow
from api.db.quizzes import Quizzes
from core.quiz.questions import Question

DAY = timedelta(days=1)
NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
OFFER = "We need a data analyst who knows Python and SQL, three years of experience. " * 2


@pytest.fixture
def world(empty_engine):
    analyses = Analyses(empty_engine)
    cv = analyses.add_cv("owner-1", retention=DAY, language="en", text="A CV.", pages=1,
                         scanned=False, score=70, report={})
    offer = analyses.add_offer("owner-1", retention=DAY, text=OFFER)
    return Quizzes(empty_engine), analyses, cv, offer


def a_question(**changes):
    values = {"skill_key": "esco:sql", "language": "en", "difficulty": 2,
              "stem": "Which clause filters rows after grouping?",
              "choices": ("HAVING", "WHERE", "ORDER BY", "LIMIT"), "answers": (0,),
              "explanation": "HAVING filters groups."}
    return Question(**{**values, **changes})


def start(world, owner="owner-1", language="en"):
    quizzes, _, cv, offer = world
    return quizzes.create(owner, cv.id, offer.id, language=language, retention=DAY)


def test_a_quiz_starts_preparing_with_nothing_planned_yet(world):
    quiz, created = start(world)

    assert created and quiz.status == "preparing" and quiz.planned_count is None
    assert quiz.finished_at is None and quiz.skill_keys == [] and quiz.id.version == 7


def test_asking_again_while_one_is_running_gives_the_same_quiz(world):
    first, created = start(world)

    second, created_again = start(world)

    assert (created, created_again) == (True, False) and second.id == first.id


def test_another_language_is_another_quiz(world):
    assert start(world)[0].id != start(world, language="fr")[0].id


def test_once_finished_a_new_quiz_can_be_started(world):
    quizzes = world[0]
    first, _ = start(world)
    quizzes.finish_preparation(first.id, status="ready")
    quizzes.mark_finished(first.id, NOW)

    second, created = start(world)

    assert created and second.id != first.id


def test_a_quiz_that_failed_does_not_block_a_new_one(world):
    quizzes = world[0]
    first, _ = start(world)
    quizzes.finish_preparation(first.id, status="failed", failure="no_skill")

    assert start(world)[1] is True


def test_the_skills_chosen_are_kept_with_their_titles(world):
    quizzes = world[0]
    quiz, _ = start(world)

    quizzes.plan(quiz.id, [("esco:sql", "SQL"), ("tool:docker", "Docker")])

    planned = quizzes.get("owner-1", quiz.id)
    assert (planned.skill_keys, planned.skill_titles, planned.planned_count) == (
        ["esco:sql", "tool:docker"], ["SQL", "Docker"], 6)


def test_questions_are_copied_in_order_with_the_order_of_their_choices(world):
    quizzes = world[0]
    quiz, _ = start(world)

    quizzes.add_item(quiz.id, skill_title="SQL", question=a_question(difficulty=1), shuffle=[2, 0, 3, 1])
    quizzes.add_item(quiz.id, skill_title="SQL", question=a_question(difficulty=2), shuffle=[0, 1, 2, 3])

    items = quizzes.items(quiz.id)
    assert [item.position for item in items] == [1, 2] and items[0].shuffle == [2, 0, 3, 1]
    assert (items[0].stem, items[0].choices, items[0].answers) == (
        a_question().stem, ["HAVING", "WHERE", "ORDER BY", "LIMIT"], [0])
    assert items[0].sent_at is None and items[0].answered_at is None


def test_the_time_starts_at_the_first_sending_and_never_again(world):
    quizzes = world[0]
    quiz, _ = start(world)
    item = quizzes.add_item(quiz.id, skill_title="SQL", question=a_question(), shuffle=[0, 1, 2, 3])

    first = quizzes.mark_sent(item.id, NOW)
    again = quizzes.mark_sent(item.id, NOW + timedelta(seconds=30))

    assert first.sent_at == again.sent_at == NOW


def test_the_first_answer_counts_and_a_second_one_is_told_apart(world):
    quizzes = world[0]
    quiz, _ = start(world)
    item = quizzes.add_item(quiz.id, skill_title="SQL", question=a_question(), shuffle=[0, 1, 2, 3])
    quizzes.mark_sent(item.id, NOW)

    first, accepted = quizzes.record_answer(item.id, picked=2, answered_at=NOW, late=False)
    second, accepted_again = quizzes.record_answer(item.id, picked=1, answered_at=NOW, late=True)

    assert (accepted, accepted_again) == (True, False)
    assert (second.picked, second.late) == (2, False) == (first.picked, first.late)


def test_an_answer_may_be_no_answer_at_all(world):
    quizzes = world[0]
    quiz, _ = start(world)
    item = quizzes.add_item(quiz.id, skill_title="SQL", question=a_question(), shuffle=[0, 1, 2, 3])
    quizzes.mark_sent(item.id, NOW)

    answered, _ = quizzes.record_answer(item.id, picked=None, answered_at=NOW, late=False)

    assert answered.picked is None and answered.answered_at == NOW


def test_what_belongs_to_someone_else_or_has_expired_is_not_found(world, empty_engine):
    quizzes = world[0]
    quiz, _ = start(world)

    assert quizzes.get("owner-2", quiz.id) is None
    with empty_engine.begin() as connection:
        connection.execute(text("UPDATE quizzes SET created_at = now() - interval '2 days', "
                                "expires_at = now() - interval '1 day'"))
    assert quizzes.get("owner-1", quiz.id) is None


def test_a_quiz_still_preparing_is_listed_for_the_server_to_resume(world):
    quizzes = world[0]
    waiting, _ = start(world)
    done, _ = start(world, language="fr")
    quizzes.finish_preparation(done.id, status="ready")

    assert quizzes.preparing() == [waiting.id]


def test_deleting_the_cv_deletes_its_quizzes_and_their_questions(world, empty_engine):
    quizzes, _, cv, _ = world
    quiz, _ = start(world)
    quizzes.add_item(quiz.id, skill_title="SQL", question=a_question(), shuffle=[0, 1, 2, 3])

    with empty_engine.begin() as connection:
        connection.execute(text("DELETE FROM cvs WHERE id = :id"), {"id": cv.id})

    with empty_engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM quizzes")).scalar() == 0
        assert connection.execute(text("SELECT count(*) FROM quiz_items")).scalar() == 0


def test_purging_removes_the_quizzes_that_have_expired(world, empty_engine):
    quiz, _ = start(world)
    with empty_engine.begin() as connection:
        connection.execute(text("UPDATE quizzes SET created_at = now() - interval '2 days', "
                                "expires_at = now() - interval '1 day'"))

    assert world[1].purge_expired() >= 1
    with empty_engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM quizzes")).scalar() == 0
    assert quiz.id


# The tables refuse what the program would never write


def quiz_row(world, **changes):
    _, _, cv, offer = world
    row = {"owner_id": "owner-1", "cv_id": cv.id, "offer_id": offer.id, "language": "en",
           "expires_at": text("now() + interval '1 day'")}
    return {**row, **changes}


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"language": "de"}, id="language"),
        pytest.param({"status": "done"}, id="status"),
        pytest.param({"status": "failed"}, id="failed without a reason"),
        pytest.param({"failure": "no_skill"}, id="a reason without failing"),
        pytest.param({"planned_count": 13}, id="more than twelve questions"),
        pytest.param({"skill_keys": ["a"], "skill_titles": []}, id="skills and titles differ"),
        pytest.param({"skill_keys": list("abcde"), "skill_titles": list("abcde")}, id="five skills"),
        pytest.param({"expires_at": text("now() - interval '1 day'")}, id="expired before it exists"),
        pytest.param({"owner_id": ""}, id="no owner"),
    ],
)
def test_a_bad_quiz_is_refused_by_the_table_itself(world, empty_engine, changes):
    with pytest.raises(IntegrityError), empty_engine.begin() as connection:
        connection.execute(insert(QuizRow.__table__).values(**quiz_row(world, **changes)))


def item_row(quiz_id, **changes):
    row = {"quiz_id": quiz_id, "position": 1, "skill_key": "esco:sql", "skill_title": "SQL",
           "level": 2, "stem": "A question?", "choices": ["a", "b", "c", "d"], "answers": [0],
           "explanation": "Because.", "shuffle": [0, 1, 2, 3]}
    return {**row, **changes}


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"level": 4}, id="level"),
        pytest.param({"position": 13}, id="position"),
        pytest.param({"choices": ["a", "b", "c"]}, id="three choices"),
        pytest.param({"answers": [0, 0]}, id="the same answer twice"),
        pytest.param({"answers": [4]}, id="an answer that is not a choice"),
        pytest.param({"shuffle": [0, 0, 1, 2]}, id="an order that repeats a choice"),
        pytest.param({"shuffle": [0, 1, 2]}, id="an order of three"),
        pytest.param({"shuffle": [1, 2, 3, 4]}, id="an order outside the choices"),
        pytest.param({"picked": 1}, id="picked without being answered"),
        pytest.param({"answered_at": NOW, "picked": 1}, id="answered without being sent"),
        pytest.param({"sent_at": NOW, "answered_at": NOW, "picked": 4}, id="a choice that is not shown"),
        pytest.param({"late": True}, id="late without an answer"),
    ],
)
def test_a_bad_question_of_a_quiz_is_refused_by_the_table_itself(world, empty_engine, changes):
    quiz, _ = start(world)

    with pytest.raises(IntegrityError), empty_engine.begin() as connection:
        connection.execute(insert(QuizItemRow.__table__).values(**item_row(quiz.id, **changes)))


def test_two_questions_cannot_take_the_same_place(world, empty_engine):
    quiz, _ = start(world)
    with empty_engine.begin() as connection:
        connection.execute(insert(QuizItemRow.__table__).values(**item_row(quiz.id)))

    with pytest.raises(IntegrityError), empty_engine.begin() as connection:
        connection.execute(insert(QuizItemRow.__table__).values(**item_row(quiz.id)))
