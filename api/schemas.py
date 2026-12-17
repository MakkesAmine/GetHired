"""What goes in and out of the API. Names are camelCase, as the interface (TypeScript) writes them.

Requests refuse fields they do not know: nobody can slip a field into a body and hope it is used.
"""

import re
from datetime import date, datetime
from typing import Annotated, Literal
from urllib.parse import urlparse
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.alias_generators import to_camel

from core.resume import Resume, SkillGroup

Language = Literal["fr", "en"]


class Out(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class In(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid")


# The contact details of an account

EMAIL_SHAPE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_LINKS, MAX_LINK_CHARACTERS = 6, 300


def web_address(value: str) -> str:
    """An http or https address with a host, or a refusal: nothing like `javascript:` gets stored."""
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or len(value) > MAX_LINK_CHARACTERS:
        raise ValueError("must be an http or https address of at most 300 characters")
    return value


class ProfileIn(In):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", str_strip_whitespace=True)

    full_name: str = Field("", max_length=200)
    email: str = Field("", max_length=254)
    phone: str = Field("", max_length=40)
    city: str = Field("", max_length=120)
    links: list[str] = Field(default_factory=list, max_length=MAX_LINKS * 2)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        if value and not EMAIL_SHAPE.match(value):
            raise ValueError("is not an e-mail address")
        return value

    @field_validator("links")
    @classmethod
    def _links(cls, values: list[str]) -> list[str]:
        kept = [web_address(value) for value in values if value]
        if len(kept) > MAX_LINKS:
            raise ValueError(f"at most {MAX_LINKS} links")
        return kept


class ProfileOut(Out):
    full_name: str
    email: str
    phone: str
    city: str
    links: list[str]


# Applications

Status = Literal["to_apply", "sent", "followed_up", "interview", "offer", "rejected", "abandoned"]
# The fields of an application that may be emptied: the others always hold something.
CLEARABLE = {"applied_on", "next_action_on", "match_id"}


def job_link(value: str) -> str:
    """Empty, or an http or https address: what a click opens is never a script."""
    if not value:
        return value
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("must be an http or https address")
    return value


class ApplicationIn(In):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", str_strip_whitespace=True)

    company: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=200)
    location: str = Field("", max_length=200)
    url: str = Field("", max_length=2000)
    status: Status = "to_apply"
    applied_on: date | None = None
    next_action: str = Field("", max_length=200)
    next_action_on: date | None = None
    notes: str = Field("", max_length=5000)
    offer_text: str = Field("", max_length=20_000)
    match_id: UUID | None = None

    _url = field_validator("url")(job_link)


class ApplicationPatch(In):
    """Only what is sent is changed."""

    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", str_strip_whitespace=True)

    company: str | None = Field(None, min_length=1, max_length=200)
    title: str | None = Field(None, min_length=1, max_length=200)
    location: str | None = Field(None, max_length=200)
    url: str | None = Field(None, max_length=2000)
    status: Status | None = None
    applied_on: date | None = None
    next_action: str | None = Field(None, max_length=200)
    next_action_on: date | None = None
    notes: str | None = Field(None, max_length=5000)
    offer_text: str | None = Field(None, max_length=20_000)
    match_id: UUID | None = None

    @field_validator("url")
    @classmethod
    def _url(cls, value: str | None) -> str | None:
        return None if value is None else job_link(value)

    @model_validator(mode="after")
    def _nothing_emptied_that_cannot_be(self):
        empty = [name for name in self.model_fields_set - CLEARABLE if getattr(self, name) is None]
        if empty:
            raise ValueError(f"{', '.join(sorted(empty))} cannot be emptied")
        return self


class MatchLink(Out):
    id: UUID
    cv_id: UUID


class ApplicationSummary(Out):
    id: UUID
    company: str
    title: str
    location: str
    url: str
    status: Status
    applied_on: date | None
    next_action: str
    next_action_on: date | None
    match: MatchLink | None  # the comparison it came from, while that one is still kept
    match_score: int | None
    created_at: datetime
    updated_at: datetime


class ApplicationEventOut(Out):
    from_status: Status | None
    to_status: Status
    at: datetime


class ApplicationOut(ApplicationSummary):
    notes: str
    offer_text: str
    events: list[ApplicationEventOut]


class ApplicationList(Out):
    items: list[ApplicationSummary]


class Funnel(Out):
    applied: int
    interview: int
    offer: int


class WeekCount(Out):
    week_start: date  # the Monday
    applied: int


class Upcoming(Out):
    id: UUID
    company: str
    title: str
    next_action: str
    next_action_on: date
    status: Status


class ApplicationStats(Out):
    total: int
    by_status: dict[str, int]
    funnel: Funnel
    weekly: list[WeekCount]
    upcoming: list[Upcoming]
    average_match: int | None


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


class DurableCounts(Out):
    """What has no expiry: it goes only when the person removes it, or deletes the account."""

    applications: int
    profiles: int
    letters: int
    resumes: int


class AllDataCounts(DataCounts, DurableCounts):
    pass


class EverythingErased(Out):
    deleted: AllDataCounts


class Me(Out):
    id: str
    kind: Literal["guest", "user"]
    data: DataCounts  # what is kept for this owner, and not expired
    durable: DurableCounts  # what has no expiry
    expires_at: datetime | None  # when the first of it is erased


class Adopted(Out):
    moved: DataCounts  # how many of each came from the guest


class Erased(Out):
    deleted: DataCounts  # how many of each were deleted


class SkillOut(Out):
    title: str
    title_fr: str | None = None  # shown in a French interface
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


# Rewrites


class LineReason(Out):
    kind: Literal["number", "skill", "name", "responsibility", "exaggeration", "creation", "language"]
    found: str


class RewriteLine(Out):
    line: str
    problems: list[Literal["no_action_verb", "no_figure", "too_long"]]
    suggestion: str | None
    status: Literal["verified", "to_check", "refused", "unchanged"]
    reasons: list[LineReason]
    choice: Literal["accepted", "rejected"] | None
    text: str | None  # the person's own wording of an accepted line


class RewriteOut(Out):
    id: UUID
    cv_id: UUID
    model: str
    lines: list[RewriteLine]
    created_at: datetime


class LineChoice(In):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    choice: Literal["accepted", "rejected"] | None = None
    text: str | None = Field(None, max_length=600)


# Cover letters


OneLine = Annotated[str, AfterValidator(lambda value: " ".join(value.split()))]


class LetterIn(In):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", str_strip_whitespace=True)

    cv_id: UUID
    offer_id: UUID
    company: OneLine = Field(min_length=1, max_length=200)
    title: OneLine = Field(min_length=1, max_length=200)
    language: Literal["fr", "en"]
    tone: Literal["formal", "warm"] = "formal"


class LetterPatch(In):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", str_strip_whitespace=True)

    body: str = Field(None, min_length=1, max_length=6000)
    company: OneLine = Field(None, min_length=1, max_length=200)
    title: OneLine = Field(None, min_length=1, max_length=200)


class LetterReason(Out):
    kind: Literal["number", "skill", "name", "responsibility", "exaggeration", "creation", "language", "hole", "agreement"]
    found: str


class LetterCheck(Out):
    sentence: str
    reasons: list[LetterReason]


class LetterSummary(Out):
    id: UUID
    company: str
    title: str
    language: Literal["fr", "en"]
    updated_at: datetime


class LetterOut(LetterSummary):
    tone: Literal["formal", "warm"]
    body: str
    checks: list[LetterCheck]
    removed: int
    model: str
    created_at: datetime


class LetterList(Out):
    items: list[LetterSummary]


# CVs written in the app


Country = Literal["fr", "ca", "uk"]


class ResumeIn(In):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    language: Language = "fr"
    country: Country = "fr"
    data: Resume


class ResumeSave(ResumeIn):
    version: int = Field(ge=1)


class ResumeSummary(Out):
    id: UUID
    name: str
    language: Language
    country: Country
    updated_at: datetime


class ResumeOut(ResumeSummary):
    data: Resume
    version: int
    created_at: datetime


class ResumeList(Out):
    items: list[ResumeSummary]


class ScoreIn(In):
    language: Language = "fr"
    data: Resume


class ScoreCategory(Out):
    name: str
    label: str
    points: int
    maximum: int


class ScoredLine(Out):
    text: str
    problems: list[Literal["no_action_verb", "no_figure", "too_long"]]


class DocumentBlock(Out):
    """One line of the document as the files hold it: what the preview shows."""

    kind: Literal["name", "headline", "contacts", "heading", "entry", "bullet", "text"]
    text: str


class ScoreOut(Out):
    score: int
    categories: list[ScoreCategory]
    advice: list[str]
    lines: list[ScoredLine]
    blocks: list[DocumentBlock]


class FromCv(In):
    cv_id: UUID


class DraftContacts(Out):
    full_name: str
    email: str
    phone: str
    links: list[str]


class DraftCheck(Out):
    path: str
    words: list[str]


class DraftOut(Out):
    data: Resume
    contacts: DraftContacts
    checks: list[DraftCheck]
    omitted: list[str]  # lines of the CV that the draft does not hold


# Adapting a CV to an offer


class AdaptIn(In):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", str_strip_whitespace=True)

    data: Resume
    language: Language = "fr"
    offer_text: str = Field(min_length=20, max_length=20000)
    company: str = Field("", max_length=200)
    title: str = Field("", max_length=200)


class ChangeOut(Out):
    kind: Literal["summary", "line", "skills"]
    status: Literal["verified", "to_check"]
    before: str
    after: str
    section: Literal["", "experiences", "projects"]
    reasons: list[LetterReason]
    groups: list[SkillGroup]


class AdaptOut(Out):
    changes: list[ChangeOut]
    missing: list[str]  # asked by the offer and not in the CV: never added
    refused: int


class MatchIn(In):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", str_strip_whitespace=True)

    data: Resume
    language: Language = "fr"
    offer_text: str = Field(min_length=20, max_length=20000)


class MatchScoreOut(Out):
    score: int
    missing: list[str]
