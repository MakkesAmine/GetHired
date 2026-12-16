"""The worker that prepares a quiz in the background: it chooses the skills, takes or writes the
questions one by one, and leaves the quiz in a state the routes can serve."""

import random
import time
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from api.db.analyses import Analyses
from api.db.bank import PostgresQuestionBank
from api.db.quizzes import Quizzes
from api.quiz_worker import Busy, QuizPreparer
from core.extraction import Skill
from core.llm import LlmQuota
from core.quiz.generate import Generator
from core.quiz.questions import Question
from core.quiz.skills import Details, SkillCatalog

DAY = timedelta(days=1)
NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
NAMES = ("Python", "SQL", "Docker")
CV_TEXT = "Experience\nData analyst, 2023 - 2024\nBuilt dashboards with Python and SQL\nSkills: Python, SQL, Docker\n"
OFFER_TEXT = "Data analyst wanted.\nWe need Python, SQL and Docker.\n3 years of experience required.\n"


class Finder:
    def find(self, text, listed=""):
        where = f"{text}\n{listed}".lower()
        return [Skill(n, f"known:{n}", n, 1.0) for n in NAMES if n.lower() in where]


class Embedder:
    def queries(self, texts):
        return np.ones((len(texts), 2), dtype=np.float32) / np.sqrt(2)

    passages = queries


def catalog():
    found = SkillCatalog([])
    for name in NAMES:
        found.entries[f"known:{name}"] = Details(
            f"known:{name}", "knowledge", name, f"{name} (fr)", f"About {name}.", f"À propos de {name}."
        )
    return found


def a_question(name, level, language="en", **changes):
    values = {"skill_key": f"known:{name}", "language": language, "difficulty": level,
              "stem": f"What is true of {name} at level {level}, in {language}?",
              "choices": ("the first", "the second", "the third", "the fourth"), "answers": (0,),
              "explanation": f"Because of {name}."}
    return Question(**{**values, **changes})


class Writer:
    """A model that writes nothing: every question must come from the bank, or fail like Groq."""

    def __init__(self, error=None):
        self.error, self.calls = error, 0

    def __call__(self, prompt):
        self.calls += 1
        raise self.error or AssertionError("no model should be asked")


@pytest.fixture
def world(empty_engine):
    analyses = Analyses(empty_engine)
    cv = analyses.add_cv("owner-1", retention=DAY, language="en", text=CV_TEXT, pages=1,
                         scanned=False, score=70, report={})
    offer = analyses.add_offer("owner-1", retention=DAY, text=OFFER_TEXT * 2)
    bank = PostgresQuestionBank(empty_engine)
    quizzes = Quizzes(empty_engine)

    class World:
        pass

    w = World()
    w.engine, w.analyses, w.cv, w.offer, w.bank, w.quizzes = empty_engine, analyses, cv, offer, bank, quizzes

    def fill(names=NAMES, language="en", levels=(1, 2, 3)):
        for name in names:
            for level in levels:
                bank.add(a_question(name, level, language))

    def preparer(write=None, finder=None):
        write = write or Writer()
        generator = Generator(write, Writer(), Writer(), bank, random.Random(0), per_level=1)
        w.write = write
        return QuizPreparer(quizzes, analyses, finder or Finder(), Embedder(), catalog(), generator,
                            rng=random.Random(1), clock=lambda: NOW)

    def start(language="en"):
        return quizzes.create("owner-1", cv.id, offer.id, language=language, retention=DAY)[0]

    w.fill, w.preparer, w.start = fill, preparer, start
    return w


def test_the_questions_come_from_the_bank_in_the_order_of_the_skills_and_levels(world):
    world.fill()
    quiz = world.start()

    world.preparer().prepare(quiz.id)

    done = world.quizzes.get("owner-1", quiz.id)
    items = world.quizzes.items(quiz.id)
    assert (done.status, done.planned_count, done.quota_reached) == ("ready", 9, False)
    assert sorted(done.skill_keys) == sorted(f"known:{name}" for name in NAMES)
    assert [item.position for item in items] == list(range(1, 10))
    assert [item.level for item in items] == [1, 2, 3] * 3
    assert all(sorted(item.shuffle) == [0, 1, 2, 3] for item in items)
    assert world.write.calls == 0


def test_the_shuffles_differ_from_one_question_to_the_next(world):
    world.fill()
    quiz = world.start()

    world.preparer().prepare(quiz.id)

    assert len({tuple(item.shuffle) for item in world.quizzes.items(quiz.id)}) > 1


def test_the_skills_are_named_in_the_language_of_the_quiz(world):
    world.fill(language="fr")
    quiz = world.start(language="fr")

    world.preparer().prepare(quiz.id)

    assert all(title.endswith("(fr)") for title in world.quizzes.get("owner-1", quiz.id).skill_titles)


def test_a_cv_and_an_offer_with_no_skill_in_common_leave_nothing_to_ask(world, empty_engine):
    class Nothing(Finder):
        def find(self, text, listed=""):
            return []

    quiz = world.start()

    world.preparer(finder=Nothing()).prepare(quiz.id)

    done = world.quizzes.get("owner-1", quiz.id)
    assert (done.status, done.failure) == ("failed", "no_skill")


def test_a_question_that_cannot_be_written_is_skipped_and_the_limit_is_said(world):
    world.fill(names=("Python", "SQL"))  # nothing for Docker: it would have to be written
    quiz = world.start()

    world.preparer(write=Writer(LlmQuota("per day"))).prepare(quiz.id)

    done = world.quizzes.get("owner-1", quiz.id)
    assert (done.status, done.quota_reached, len(world.quizzes.items(quiz.id))) == ("ready", True, 6)


def test_a_quiz_with_no_question_at_all_fails_and_says_why(world):
    quiz = world.start()

    world.preparer(write=Writer(LlmQuota("per day"))).prepare(quiz.id)

    done = world.quizzes.get("owner-1", quiz.id)
    assert (done.status, done.failure, done.quota_reached) == ("failed", "nothing_prepared", True)


def test_an_error_on_one_question_costs_that_question_only(world):
    world.fill(names=("Python", "SQL"))
    quiz = world.start()

    world.preparer(write=Writer(RuntimeError("the network dropped"))).prepare(quiz.id)

    assert world.quizzes.get("owner-1", quiz.id).status == "ready"
    assert len(world.quizzes.items(quiz.id)) == 6


def test_preparing_again_adds_nothing_that_is_already_there(world):
    world.fill()
    quiz = world.start()
    preparer = world.preparer()
    preparer.prepare(quiz.id)

    preparer.prepare(quiz.id)

    assert len(world.quizzes.items(quiz.id)) == 9


def test_a_preparation_that_was_cut_off_goes_on_where_it_stopped(world):
    world.fill()
    quiz = world.start()
    first = world.preparer()
    first.prepare(quiz.id)
    with world.engine.begin() as connection:  # the server stopped after three questions
        from sqlalchemy import text

        connection.execute(text("DELETE FROM quiz_items WHERE position > 3"))
        connection.execute(text("UPDATE quizzes SET status = 'preparing'"))

    world.preparer().prepare(quiz.id)

    assert [item.position for item in world.quizzes.items(quiz.id)] == list(range(1, 10))


def test_a_quiz_answered_while_it_was_being_prepared_is_finished_when_the_preparation_ends(world):
    world.fill()
    quiz = world.start()
    preparer = world.preparer()
    # the first questions are ready and answered before the last ones exist
    world.quizzes.plan(quiz.id, [(f"known:{n}", n) for n in NAMES])
    preparer.prepare(quiz.id)
    with world.engine.begin() as connection:
        from sqlalchemy import text

        connection.execute(text("UPDATE quizzes SET status = 'preparing'"))
        connection.execute(text("UPDATE quiz_items SET sent_at = now(), answered_at = now(), picked = 0"))

    preparer.prepare(quiz.id)

    assert world.quizzes.get("owner-1", quiz.id).finished_at == NOW


def test_a_quiz_whose_cv_has_expired_fails_instead_of_staying_stuck(world):
    quiz = world.start()
    with world.engine.begin() as connection:
        from sqlalchemy import text

        connection.execute(text("UPDATE cvs SET created_at = now() - interval '2 days', "
                                "expires_at = now() - interval '1 day'"))

    world.preparer().prepare(quiz.id)

    assert world.quizzes.get_any(quiz.id).status == "failed"


# The queue


def test_quizzes_wait_their_turn_and_the_queue_has_a_limit(world):
    preparer = world.preparer()
    for _ in range(QuizPreparer.MAX_WAITING):
        preparer.submit(world.start().id)  # the same quiz again and again: one place each

    with pytest.raises(Busy):
        preparer.submit(world.start().id)


def test_draining_prepares_what_is_waiting_in_order(world):
    world.fill()
    first = world.start()
    second = world.start(language="fr")
    world.fill(language="fr")
    preparer = world.preparer()
    preparer.submit(first.id)
    preparer.submit(second.id)

    preparer.drain()

    assert [world.quizzes.get_any(q.id).status for q in (first, second)] == ["ready", "ready"]


def test_after_a_restart_the_quizzes_that_were_preparing_are_put_back_in_the_queue(world):
    world.fill()
    quiz = world.start()
    preparer = world.preparer()

    preparer.resume()
    preparer.drain()

    assert world.quizzes.get_any(quiz.id).status == "ready"


def test_in_the_background_a_submitted_quiz_gets_ready_by_itself(world):
    world.fill()
    quiz = world.start()
    preparer = world.preparer()
    preparer.start()
    try:
        preparer.submit(quiz.id)
        for _ in range(100):
            if world.quizzes.get_any(quiz.id).status != "preparing":
                break
            time.sleep(0.05)
    finally:
        preparer.stop()

    assert world.quizzes.get_any(quiz.id).status == "ready"
