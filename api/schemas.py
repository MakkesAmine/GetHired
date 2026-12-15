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
    advice: list[str]
    hidden: list[HiddenNote]  # invisible text that was left out of the reading
    created_at: datetime
    expires_at: datetime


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
