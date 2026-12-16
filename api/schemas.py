"""What goes in and out of the API. Names are camelCase, as the interface (TypeScript) writes them.

Requests refuse fields they do not know: nobody can slip a field into a body and hope it is used.
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

Language = Literal["fr", "en"]


class Out(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class In(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid")


class Category(Out):
    name: str
    label: str
    points: int
    maximum: int


class HiddenNote(Out):
    reason: str
    label: str


class CvAnalysis(Out):
    id: UUID
    language: Language
    score: int
    scanned: bool  # the file was a picture: there was nothing to read
    pages: int | None  # a Word file has none
    categories: list[Category]
    advice: list[str]  # empty for a guest: the corrections are for people with an account
    advice_count: int  # how many there are, so that a guest knows what an account unlocks
    advice_locked: bool
    hidden: list[HiddenNote]  # invisible text that was left out of the reading
    created_at: datetime
    expires_at: datetime


class DataCounts(Out):
    cvs: int
    offers: int
    matches: int
    quizzes: int


class Me(Out):
    id: str
    kind: Literal["guest", "user"]
    data: DataCounts  # what is kept for this owner, and not expired
    expires_at: datetime | None  # when the first of it is erased


class Adopted(Out):
    moved: DataCounts  # how many of each came from the guest


class Erased(Out):
    deleted: DataCounts  # how many of each were deleted


class SkillOut(Out):
    title: str
    key: str | None  # empty when the words do not match a known skill


class OfferCreate(In):
    text: str = Field(min_length=50, max_length=20_000)


class OfferAnalysis(Out):
    id: UUID
    skills: list[SkillOut]
    optional_skills: list[SkillOut]
    years_asked: int | None
    degree_asked: int | None
    languages: list[str]
    driving_licence: bool
    created_at: datetime
    expires_at: datetime


class QuizCreate(In):
    cv_id: UUID
    offer_id: UUID
    language: Language = "fr"


class QuizState(Out):
    id: UUID
    language: Language
    status: Literal["preparing", "ready", "failed"]
    failure: Literal["no_skill", "nothing_prepared"] | None
    quota_reached: bool  # the models are out of requests for now: some questions could not be written
    skills: list[str]
    planned_count: int | None  # None until the skills are chosen
    prepared_count: int
    answered_count: int
    finished: bool
    created_at: datetime
    expires_at: datetime


class AskedQuestion(Out):
    """A question as the candidate sees it: no answer, no explanation, choices in a mixed order."""

    number: int
    skill: str
    level: int
    stem: str
    choices: list[str]
    seconds_left: float


class NextQuestion(Out):
    state: Literal["question", "preparing", "finished", "failed"]
    question: AskedQuestion | None = None
    retry_after: int | None = None


class AnswerIn(In):
    number: int = Field(ge=1, le=12)
    choice: int | None = Field(default=None, ge=0, le=3)  # a position among the choices shown


class AnswerOut(Out):
    number: int
    late: bool
    finished: bool


class OutcomeOut(Out):
    number: int
    skill: str
    level: int
    stem: str
    your_choice: str | None
    right_choices: list[str]
    right: bool
    late: bool
    explanation: str


class SkillVerdict(Out):
    skill: str
    right: int
    asked: int
    verdict: str
    label: str


class QuizResult(Out):
    quiz_id: UUID
    right: int
    total: int
    skills: list[SkillVerdict]
    outcomes: list[OutcomeOut]
    limits: str
    warning: str


class MatchCreate(In):
    cv_id: UUID
    offer_id: UUID
    language: Language = "fr"


class SignalOut(Out):
    name: str
    label: str
    earned: int | None  # empty when the offer does not ask: the line earns and costs nothing
    worth: int | None
    detail: str
    missing: list[str]


class MatchResult(Out):
    id: UUID
    cv_id: UUID
    offer_id: UUID
    language: Language
    score: int
    model_rank: float | None  # a reference beside the score, never the score
    note: str
    signals: list[SignalOut]
    created_at: datetime
    expires_at: datetime
