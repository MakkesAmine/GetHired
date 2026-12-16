"""Writes the questions of a skill: from the bank when it has enough, else with a graph.

    write ─► check by code ─► a second model reviews the ─► it answers, without ─► advanced level:
      ▲          │ refused    proposed answer and names     being told the          a model of
      │          │            any other correct one         solution                another family
      │          │                   │ refused                  │ refused           hunts errors
      │          │                   │                          │                        │ refused
      └──────────┴───────────────────┴──────────────────────────┴────────────────────────┘
      at most three attempts (LangGraph); what passes is kept in the bank

A second correct answer found by the review is accepted with the first; three are refused.
Every refusal is kept with its reason, so the quality can be measured and reviewed.
A level is filled up to `per_level` questions, one new question for each quiz that asks for it;
after that they are drawn at random. Adding to a level that has a question gets one attempt, and
when a new one cannot be written the bank serves what it has.
"""

import os
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import TypedDict

# LangGraph's library can send traces to an outside service: off, whatever the computer says.
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from langgraph.graph import END, START, StateGraph

from core.llm import LlmQuota
from core.quiz.bank import MadeBy, QuestionStore
from core.quiz.questions import (
    MAX_RIGHT,
    Question,
    critic_prompt,
    generation_prompt,
    parse_critic,
    parse_question,
    parse_review,
    parse_solution,
    points_at_a_choice,
    problems,
    review_prompt,
    solving_prompt,
)
from core.quiz.skills import Details

MAX_ATTEMPTS = 3
ADVANCED = 3  # the level the second reader looks at
ASKED_IN_PROMPT = 12  # earlier questions of the skill shown to the writer: the prompt stays short


@dataclass
class Made:
    """What came out of the graph for one skill."""

    question: Question | None
    attempts: int
    refused: list[tuple[Question | None, list[str]]] = field(default_factory=list)
    from_bank: bool = False

    @property
    def rejections(self) -> list[str]:
        return [reason for _, reasons in self.refused for reason in reasons]


class _State(TypedDict):
    skill: Details
    language: str
    difficulty: int
    attempts: int
    allowed: int
    draft: Question | None
    question: Question | None
    refused: list


class Generator:
    def __init__(
        self,
        write: Callable[[str], str],
        solve: Callable[[str], str],
        review: Callable[[str], str],
        bank: QuestionStore,
        rng: random.Random | None = None,
        critic: Callable[[str], str] | None = None,  # reads the advanced questions once more
        per_level: int = 1,  # questions to collect for a skill at a level
        clock: Callable[[], float] = time.monotonic,
        quota_pause_seconds: float = 1800,  # how long a model whose requests ran out is left alone
    ):
        self.write, self.solve, self.review, self.critic = write, solve, review, critic
        self.bank, self.per_level = bank, per_level
        self.rng = rng or random.Random()  # noqa: S311  it only varies the questions drawn: no secret
        self.errors: list[str] = []  # why a model did not answer
        self.clock, self.quota_pause_seconds = clock, quota_pause_seconds
        # The models whose requests ran out, and when. A server that runs for days must not keep
        # refusing at noon what the day's limit has given back at midnight.
        self.spent: dict[Callable, tuple[LlmQuota, float]] = {}
        self.graph = self._build()

    def __call__(self, skill: Details, language: str, difficulty: int) -> Made:
        known = self.bank.find(skill.key, language, difficulty)
        if len(known) >= self.per_level:
            return Made(self.rng.choice(known), 0, from_bank=True)
        try:
            self._check_quota(difficulty)
            state = self.graph.invoke(
                {
                    "skill": skill,
                    "language": language,
                    "difficulty": difficulty,
                    "attempts": 0,
                    # adding to a level that can already be served is not worth several tries
                    "allowed": 1 if known else MAX_ATTEMPTS,
                    "draft": None,
                    "question": None,
                    "refused": [],
                }
            )
        except LlmQuota:
            if not known:
                raise
            return Made(self.rng.choice(known), 0, from_bank=True)
        if state["question"] is None and known:
            return Made(self.rng.choice(known), state["attempts"], state["refused"], True)
        return Made(state["question"], state["attempts"], state["refused"])

    def _check_quota(self, difficulty: int) -> None:
        """A question that cannot be finished is not started: no request is spent on it."""
        needed = [self.write, self.review, self.solve]
        if difficulty == ADVANCED and self.critic:
            needed.append(self.critic)
        for model in needed:
            if model in self.spent:
                quota, since = self.spent[model]
                if self.clock() - since < self.quota_pause_seconds:
                    raise quota
                del self.spent[model]  # the pause is over: it is asked again

    def _ask(self, model: Callable[[str], str], prompt: str) -> str | None:
        """None when the model did not answer: the network, not a reason to crash."""
        try:
            return model(prompt)
        except LlmQuota as quota:
            self.spent[model] = (quota, self.clock())
            raise
        except Exception as error:  # noqa: BLE001  another attempt
            self.errors.append(f"{type(error).__name__}: {error}")
            return None

    def _build(self):
        def retry(state: _State) -> str:
            return "write" if state["attempts"] < state["allowed"] else END

        def answered(state: _State) -> str:
            if not state["draft"]:
                return retry(state)
            advanced = self.critic and state["difficulty"] == ADVANCED
            return "second_reading" if advanced else "keep"

        graph = StateGraph(_State)
        graph.add_node("write", self._write)
        graph.add_node("check", self._check)
        graph.add_node("review", self._review)
        graph.add_node("solve", self._solve)
        graph.add_node("second_reading", self._second_reading)
        graph.add_node("keep", self._keep)
        graph.add_edge(START, "write")
        graph.add_conditional_edges("write", lambda s: "check" if s["draft"] else retry(s))
        graph.add_conditional_edges("check", lambda s: "review" if s["draft"] else retry(s))
        graph.add_conditional_edges("review", lambda s: "solve" if s["draft"] else retry(s))
        graph.add_conditional_edges("solve", answered)
        graph.add_conditional_edges("second_reading", lambda s: "keep" if s["draft"] else retry(s))
        graph.add_edge("keep", END)
        return graph.compile()

    def _refuse(self, state: _State, reasons: list[str], draft: Question | None) -> dict:
        return {"draft": None, "refused": [*state["refused"], (draft, reasons)]}

    def _write(self, state: _State) -> dict:
        skill, language = state["skill"], state["language"]
        reasons = [reason for _, found in state["refused"] for reason in found]
        prompt = generation_prompt(
            skill,
            language,
            state["difficulty"],
            list(dict.fromkeys(reasons)),
            self.bank.asked(skill.key, language)[-ASKED_IN_PROMPT:],
        )
        attempts = {"attempts": state["attempts"] + 1}
        reply = self._ask(self.write, prompt)
        if reply is None:
            return {**attempts, **self._refuse(state, ["unreachable"], None)}
        draft = parse_question(reply, skill.key, language, state["difficulty"])
        if draft is None:
            return {**attempts, **self._refuse(state, ["unreadable"], None)}
        return {**attempts, "draft": draft}

    def _check(self, state: _State) -> dict:
        draft = state["draft"]
        asked = self.bank.asked(draft.skill_key, draft.language)
        stems, answers = [stem for stem, _ in asked], [answer for _, answer in asked]
        found = problems(draft, stems, answers)
        return self._refuse(state, found, draft) if found else {}

    def _review(self, state: _State) -> dict:
        draft = state["draft"]
        reply = self._ask(self.review, review_prompt(draft))
        if reply is None:
            return self._refuse(state, ["unreachable"], draft)
        verdict = parse_review(reply)
        if verdict is None:
            return self._refuse(state, ["unreadable_check"], draft)
        right, others, explanation = verdict
        if not right:
            return self._refuse(state, ["reviewed_wrong"], draft)
        answers = tuple(dict.fromkeys([*draft.answers, *others]))
        if len(answers) > MAX_RIGHT:
            return self._refuse(state, ["too_many_right"], draft)
        if answers == draft.answers:
            return {"draft": draft}
        if not explanation:  # the writer's one may say the second answer is wrong
            return self._refuse(state, ["unreadable_check"], draft)
        if points_at_a_choice(explanation):
            return self._refuse(state, ["numbered"], draft)
        return {"draft": replace(draft, answers=answers, explanation=explanation)}

    def _solve(self, state: _State) -> dict:
        draft = state["draft"]
        order = self.rng.sample(range(len(draft.choices)), len(draft.choices))
        reply = self._ask(self.solve, solving_prompt(draft, order))
        if reply is None:
            return self._refuse(state, ["unreachable"], draft)
        solution = parse_solution(reply)
        if solution is None or not 0 <= solution[0] < len(order):
            return self._refuse(state, ["unreadable_check"], draft)
        answer, unclear = solution
        if unclear:
            return self._refuse(state, ["unclear"], draft)
        if order[answer] not in draft.answers:
            return self._refuse(state, ["disagreement"], draft)
        return {}

    def _second_reading(self, state: _State) -> dict:
        draft = state["draft"]
        reply = self._ask(self.critic, critic_prompt(draft))
        if reply is None:
            return self._refuse(state, ["unreachable"], draft)
        found = parse_critic(reply)
        if found is None:
            return self._refuse(state, ["unreadable_check"], draft)
        return self._refuse(state, ["error_found"], draft) if found else {}

    def _keep(self, state: _State) -> dict:
        self.bank.add(state["draft"], self._made_by(state["difficulty"]))
        return {"question": state["draft"]}

    def _made_by(self, difficulty: int) -> MadeBy:
        """The names of the models that handled a question of this level (a connected model
        knows its own name; a stand-in does not)."""
        second = self.critic if self.critic and difficulty == ADVANCED else None
        names = (getattr(model, "model", None) for model in (self.write, self.review, second))
        return MadeBy(*names)
