"""Taking a quiz: what is sent, the time limit, the result."""

import dataclasses
import random

import pytest

from core.quiz.questions import Question
from core.quiz.session import Asked, QuizError, QuizSession, by_skill


def made(number, answers):
    stem = f"Question number {number}?"
    choices = ("w", "x", "y", "z")
    return Question("esco:a", "en", number % 3 + 1, stem, choices, answers, f"Why {number}.")


QUESTIONS = [made(n, (n % 4,)) for n in range(3)]


class Clock:
    def __init__(self):
        self.seconds = 0.0

    def __call__(self):
        return self.seconds


def session(clock=None, seed=0, count=3):
    quiz = QuizSession(random.Random(seed), clock or Clock())
    for question in QUESTIONS[:count]:
        quiz.add(question, "SQL")
    return quiz


def right_choice(asked):
    """The number, on screen, of the correct choice (the test knows the answers)."""
    question = next(q for q in QUESTIONS if q.stem == asked.stem)
    return asked.choices.index(question.choices[question.answers[0]])


def test_a_question_is_sent_without_its_answer():
    asked = session().next()

    assert {field.name for field in dataclasses.fields(Asked)} == {
        "number",
        "skill",
        "level",
        "stem",
        "choices",
        "seconds_left",
    }
    assert sorted(asked.choices) == ["w", "x", "y", "z"]


def test_the_choices_are_shuffled_again_for_each_attempt():
    orders = {session(seed=seed).next().choices for seed in range(10)}

    assert len(orders) > 1


def test_the_result_counts_the_right_answers():
    quiz = session()
    for number in range(1, 4):
        asked = quiz.next()
        right = right_choice(asked)
        quiz.answer(number, right if number != 2 else (right + 1) % 4)

    outcomes = quiz.results()

    assert [outcome.right for outcome in outcomes] == [True, False, True]
    assert outcomes[1].right_choices == (QUESTIONS[1].choices[1],)
    assert outcomes[1].explanation == "Why 1."
    assert outcomes[1].your_choice not in outcomes[1].right_choices
    assert quiz.next() is None


def test_an_answer_after_sixty_seconds_is_not_counted():
    clock = Clock()
    quiz = session(clock, count=1)
    asked = quiz.next()
    clock.seconds = 62

    quiz.answer(1, right_choice(asked))

    [outcome] = quiz.results()
    assert outcome.late and not outcome.right


def test_reloading_the_page_does_not_give_the_time_back():
    clock = Clock()
    quiz = session(clock)
    quiz.next()
    clock.seconds = 45

    assert quiz.next().seconds_left == 15


def test_answers_cannot_be_changed_or_given_out_of_turn():
    quiz = session()
    with pytest.raises(QuizError):
        quiz.answer(1, 0)  # not asked yet
    quiz.next()
    with pytest.raises(QuizError):
        quiz.answer(2, 0)
    quiz.answer(1, 0)
    with pytest.raises(QuizError):
        quiz.answer(1, 1)


def test_there_is_no_result_before_the_end():
    quiz = session()
    quiz.next()

    with pytest.raises(QuizError):
        quiz.results()


def test_no_choice_is_a_wrong_answer():
    quiz = session(count=1)
    quiz.next()

    quiz.answer(1, None)

    [outcome] = quiz.results()
    assert outcome.your_choice is None and not outcome.right


@pytest.mark.parametrize("picked", ["w", "x"])
def test_either_of_two_correct_answers_counts(picked):
    quiz = QuizSession(random.Random(0), Clock())
    quiz.add(made(0, (0, 1)), "SQL")

    quiz.answer(1, quiz.next().choices.index(picked))

    [outcome] = quiz.results()
    assert outcome.right and outcome.right_choices == ("w", "x")


@pytest.mark.parametrize(
    "right, asked, verdict",
    [
        (3, 3, "solid"),
        (2, 3, "partial"),
        (1, 3, "weak"),
        (0, 3, "weak"),
        (2, 2, "too_few"),  # a question could not be written
    ],
)
def test_a_skill_is_judged_on_its_three_questions(right, asked, verdict):
    quiz = QuizSession(random.Random(0), Clock())
    for number in range(asked):
        quiz.add(made(number, (0,)), "SQL")
    for number in range(asked):
        choices = quiz.next().choices
        quiz.answer(number + 1, choices.index("w" if number < right else "x"))

    [skill] = by_skill(quiz.results())

    assert (skill.skill, skill.right, skill.asked, skill.verdict) == ("SQL", right, asked, verdict)
