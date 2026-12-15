"""One attempt at a quiz, as the server will run it.

A question goes out without its answer, its choices in a new order; the time starts when it is
first sent and a reload does not reset it. The result is worked out by code, and only at the end.
Either of two correct answers counts. Each skill is judged on its three questions, one a level.
"""

import random
import time
from collections.abc import Callable
from dataclasses import dataclass

from core.quiz.questions import Question

TIME_LIMIT_SECONDS = 60
GRACE_SECONDS = 1  # the time an answer takes to travel
QUESTIONS_PER_SKILL = 3


class QuizError(ValueError):
    """An answer or a request that does not fit the state of the quiz."""


@dataclass
class _Item:
    question: Question
    skill: str
    order: list[int]  # the choices, in the order they are shown
    sent_at: float | None = None
    answered: bool = False
    picked: int | None = None  # a position in the shown order
    late: bool = False


@dataclass(frozen=True)
class Asked:
    """What is sent for a question: neither the answer nor the explanation."""

    number: int
    skill: str
    level: int
    stem: str
    choices: tuple[str, ...]
    seconds_left: float


@dataclass(frozen=True)
class Outcome:
    number: int
    skill: str
    level: int
    stem: str
    your_choice: str | None
    right_choices: tuple[str, ...]
    right: bool
    late: bool
    explanation: str


@dataclass(frozen=True)
class SkillResult:
    skill: str
    right: int
    asked: int
    verdict: str  # "solid", "partial", "weak", or "too_few" questions to tell


def by_skill(outcomes: list[Outcome]) -> list[SkillResult]:
    """One line per skill, in the order they were asked."""
    results = []
    for skill in dict.fromkeys(outcome.skill for outcome in outcomes):
        own = [outcome.right for outcome in outcomes if outcome.skill == skill]
        right, asked = sum(own), len(own)
        if asked < QUESTIONS_PER_SKILL:
            verdict = "too_few"
        else:
            verdict = "solid" if right == asked else "partial" if right == asked - 1 else "weak"
        results.append(SkillResult(skill, right, asked, verdict))
    return results


class QuizSession:
    def __init__(
        self, rng: random.Random | None = None, clock: Callable[[], float] = time.monotonic
    ):
        self.rng = rng or random.SystemRandom()
        self.clock = clock
        self.items: list[_Item] = []

    def add(self, question: Question, skill: str) -> None:
        order = self.rng.sample(range(len(question.choices)), len(question.choices))
        self.items.append(_Item(question, skill, order))

    def _current(self) -> tuple[int, _Item] | None:
        return next(((n, item) for n, item in enumerate(self.items, 1) if not item.answered), None)

    def next(self) -> Asked | None:
        current = self._current()
        if current is None:
            return None
        number, item = current
        if item.sent_at is None:
            item.sent_at = self.clock()
        choices = tuple(item.question.choices[i] for i in item.order)
        left = max(0.0, TIME_LIMIT_SECONDS - (self.clock() - item.sent_at))
        level = item.question.difficulty
        return Asked(number, item.skill, level, item.question.stem, choices, left)

    def answer(self, number: int, choice: int | None) -> None:
        """`choice` is a position among the choices as shown, or None for no answer."""
        current = self._current()
        if current is None or current[0] != number or current[1].sent_at is None:
            raise QuizError(f"question {number} is not waiting for an answer")
        item = current[1]
        item.late = self.clock() - item.sent_at > TIME_LIMIT_SECONDS + GRACE_SECONDS
        item.picked = choice if choice is not None and 0 <= choice < len(item.order) else None
        item.answered = True

    def question(self, number: int) -> Question:
        return self.items[number - 1].question

    def results(self) -> list[Outcome]:
        if not self.items or self._current() is not None:
            raise QuizError("the quiz is not finished")
        outcomes = []
        for number, item in enumerate(self.items, 1):
            question, picked = item.question, item.picked
            chosen = None if picked is None else item.order[picked]
            outcomes.append(
                Outcome(
                    number,
                    item.skill,
                    question.difficulty,
                    question.stem,
                    None if chosen is None else question.choices[chosen],
                    tuple(question.choices[i] for i in question.answers),
                    chosen in question.answers and not item.late,
                    item.late,
                    question.explanation,
                )
            )
        return outcomes
