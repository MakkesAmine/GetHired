"""The addresses of the API. Every one but `health` asks for a token and works on the data of
its owner only: an identifier that is not yours answers exactly like one that does not exist."""

import hashlib
import json
import tempfile
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile
from sqlalchemy import text

from api.auth import Owner, current_owner
from api.db.analyses import StoredCv, StoredMatch, StoredOffer
from api.errors import ApiError
from api.limits import limited
from api.schemas import (
    Adopted,
    CvAnalysis,
    DataCounts,
    DurableCounts,
    Erased,
    Language,
    MatchCreate,
    MatchResult,
    Me,
    OfferAnalysis,
    OfferCreate,
)
from api.services import Services
from core.cleaning import clean_text
from core.cv_score import score_cv
from core.match_report import match_details
from core.matching import read_cv
from core.messages import CATEGORIES, HIDDEN_REASONS, UNREADABLE
from core.offer import read_offer
from core.privacy import mask_personal_data
from core.reading import MAX_BYTES, UnreadableDocument, read_document

router = APIRouter(prefix="/api")

# What a file that cannot be read is answered with: (status, stable code), message from the language.
REFUSALS = {
    "too_large": (413, "file_too_large"),
    "too_long": (422, "file_too_long"),
    "too_many_pages": (422, "too_many_pages"),
    "unknown_format": (415, "unsupported_format"),
    "damaged": (422, "damaged_file"),
}


def services_of(request: Request) -> Services:
    return request.app.state.services


Work = Annotated[Services, Depends(services_of)]
Caller = Annotated[Owner, Depends(current_owner)]


def kept_for(request: Request, owner: Owner) -> timedelta:
    settings = request.app.state.settings
    if owner.kind == "guest":
        return timedelta(hours=settings.guest_retention_hours)
    return timedelta(days=settings.user_retention_days)


def identifier(text_: str, code: str) -> UUID:
    """An address that is not an identifier finds nothing, like one that is not there."""
    try:
        return UUID(text_)
    except ValueError:
        raise ApiError(404, code, "Not found.") from None


@router.get("/health")
def health(services: Work, response: Response):
    try:
        with services.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        database = True
    except Exception:  # noqa: BLE001  any failure of the database is just "not answering"
        database = False
    response.status_code = 200 if database else 503
    return {"status": "ok" if database else "degraded", "database": database,
            "cache": services.store.check()}  # where the counters are kept now: "redis" or "memory"


@router.get("/me", response_model=Me)
def whoami(owner: Caller, services: Work):
    counts, first = services.analyses.summary(owner.id)
    durable = DurableCounts(applications=services.applications.count(owner.id),
                            profiles=services.profiles.count(owner.id),
                            letters=services.letters.count(owner.id), resumes=services.resumes.count(owner.id))
    return Me(id=owner.id, kind=owner.kind, data=DataCounts(**counts), durable=durable, expires_at=first)


@router.post("/me/adopt", response_model=Adopted)
def adopt_guest_data(request: Request, owner: Caller, services: Work):
    """Called once, by the interface, when a guest has signed in to an account: what they sent as a
    guest is now theirs. Safe to call again: the second time there is nothing left to move."""
    if owner.adopt is None:
        raise ApiError(400, "nothing_to_adopt", "The token names no guest to take over.")
    moved = services.analyses.adopt(owner.adopt, owner.id, kept_for(request, owner))
    return Adopted(moved=DataCounts(**moved))


@router.delete("/me/data", response_model=Erased)
def erase_my_data(owner: Caller, services: Work):
    """Everything that is kept about this person, at once. Nothing to confirm and nothing left."""
    return Erased(deleted=DataCounts(**services.analyses.erase(owner.id)))


# CV


def analyse_cv(services: Services, data: bytes):
    """In the thread of the work: the file lives in a folder of its own, gone when this ends."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "upload"
        path.write_bytes(data)
        document = read_document(path)
        return document, score_cv(document, services.finder.find)


def cv_out(stored: StoredCv, owner: Owner) -> CvAnalysis:
    """A guest gets the score and what it is made of; the corrections go to people with an account.
    They are left out of the reply, not hidden by the screen: whoever reads the network sees none."""
    advice = stored.report["advice"]
    locked = owner.kind == "guest"
    return CvAnalysis(**{**stored.report, "id": stored.id, "language": stored.language,
                         "score": stored.score, "scanned": stored.scanned, "pages": stored.pages,
                         "advice": [] if locked else advice, "advice_count": len(advice),
                         "advice_locked": locked,
                         "created_at": stored.created_at, "expires_at": stored.expires_at})


@router.post("/cv", status_code=201, response_model=CvAnalysis, dependencies=[limited("cv")])
def upload_cv(
    request: Request,
    response: Response,
    owner: Caller,
    services: Work,
    file: Annotated[UploadFile, File()],
    language: Annotated[Language, Form()] = "fr",
):
    data = file.file.read(MAX_BYTES + 1)  # the name of the file is never used
    try:
        if len(data) > MAX_BYTES:
            raise UnreadableDocument("too_large")
        document, report = services.work.run(analyse_cv, services, data)
    except UnreadableDocument as error:
        status, code = REFUSALS[error.reason]
        raise ApiError(status, code, UNREADABLE[error.reason][language]) from None
    stored = services.analyses.add_cv(
        owner.id,
        retention=kept_for(request, owner),
        language=language,
        text=mask_personal_data(document.text),  # name, e-mail and phone are not kept
        pages=document.pages,
        scanned=document.scanned,
        score=report.total,
        report={
            "categories": [
                {"name": name, "label": CATEGORIES[name][language], "points": points, "maximum": most}
                for name, (points, most) in report.category_scores().items()
            ],
            "advice": report.advice(language),
            "hidden": [{"reason": item.reason, "label": HIDDEN_REASONS[item.reason][language]}
                       for item in document.hidden],  # the hidden words themselves are not kept
        },
    )
    response.headers["Location"] = f"/api/cv/{stored.id}"
    return cv_out(stored, owner)


@router.get("/cv/{cv_id}", response_model=CvAnalysis)
def read_cv_analysis(cv_id: str, owner: Caller, services: Work):
    stored = services.analyses.get_cv(owner.id, identifier(cv_id, "cv_not_found"))
    if stored is None:
        raise ApiError(404, "cv_not_found", "No CV with this identifier.")
    return cv_out(stored, owner)


# Offer


def offer_out(stored: StoredOffer, asked: dict) -> OfferAnalysis:
    return OfferAnalysis(id=stored.id, created_at=stored.created_at, expires_at=stored.expires_at, **asked)


def analyse_offer(services: Services, offer_text: str) -> dict:
    """What the offer asks for, as plain data."""
    profile = read_offer(offer_text, services.finder, services.embedder.queries)

    def skills(found):
        return [{"title": skill.title, "key": skill.key, "title_fr": skill.title_fr} for skill in found]

    return {
        "skills": skills(profile.skills),
        "optional_skills": skills(profile.optional),
        "years_asked": profile.years,
        "degree_asked": profile.degree,
        "languages": sorted(profile.languages),
        "driving_licence": profile.driving,
    }


OFFER_CACHE_SECONDS = 24 * 3600


def what_the_offer_asks(services: Services, offer_text: str) -> dict:
    """Worked out once for a text, whoever pastes it: an offer belongs to nobody, so its analysis
    is shared. (A CV is never kept this way: it is a person's.)"""
    key = "offer:" + hashlib.sha256(offer_text.encode()).hexdigest()
    if (kept := services.store.get(key)) is not None:
        return json.loads(kept)
    asked = services.work.run(analyse_offer, services, offer_text)
    services.store.put(key, json.dumps(asked), OFFER_CACHE_SECONDS)
    return asked


@router.post("/offers", status_code=201, response_model=OfferAnalysis, dependencies=[limited("offers")])
def paste_offer(
    request: Request, response: Response, body: OfferCreate, owner: Caller, services: Work
):
    cleaned = clean_text(body.text)
    if len(cleaned) < 50:
        raise ApiError(422, "offer_too_short", "There is not enough readable text in this offer.")
    asked = what_the_offer_asks(services, cleaned)
    stored = services.analyses.add_offer(owner.id, retention=kept_for(request, owner), text=cleaned)
    response.headers["Location"] = f"/api/offers/{stored.id}"
    return offer_out(stored, asked)


@router.get("/offers/{offer_id}", response_model=OfferAnalysis)
def read_offer_analysis(offer_id: str, owner: Caller, services: Work):
    stored = services.analyses.get_offer(owner.id, identifier(offer_id, "offer_not_found"))
    if stored is None:
        raise ApiError(404, "offer_not_found", "No offer with this identifier.")
    return offer_out(stored, what_the_offer_asks(services, stored.text))


# Match


def compute_match(services: Services, cv_text: str, offer_text: str, language: str):
    cv = read_cv(cv_text, services.finder, services.embedder.passages)
    offer = read_offer(offer_text, services.finder, services.embedder.queries)
    return match_details(cv, offer, services.match_model, language)


def match_out(stored: StoredMatch) -> MatchResult:
    detail = stored.detail
    return MatchResult(
        id=stored.id, cv_id=stored.cv_id, offer_id=stored.offer_id, language=stored.language,
        score=stored.score, model_rank=detail["model_rank"], note=detail["note"],
        signals=detail["lines"], created_at=stored.created_at, expires_at=stored.expires_at,
    )


@router.post("/matches", status_code=201, response_model=MatchResult, dependencies=[limited("matches")])
def compare(
    request: Request, response: Response, body: MatchCreate, owner: Caller, services: Work
):
    cv = services.analyses.get_cv(owner.id, body.cv_id)
    if cv is None:
        raise ApiError(404, "cv_not_found", "No CV with this identifier.")
    offer = services.analyses.get_offer(owner.id, body.offer_id)
    if offer is None:
        raise ApiError(404, "offer_not_found", "No offer with this identifier.")
    details = services.work.run(compute_match, services, cv.text, offer.text, body.language)
    fields = asdict(details)
    stored = services.analyses.add_match(
        owner.id,
        cv.id,
        offer.id,
        retention=kept_for(request, owner),
        language=body.language,
        score=details.score,
        detail={
            "model_rank": None if fields["model_rank"] is None else float(fields["model_rank"]),
            "note": fields["note"],
            "lines": [{**line, "missing": list(line["missing"])} for line in fields["lines"]],
        },
    )
    response.headers["Location"] = f"/api/matches/{stored.id}"
    return match_out(stored)


@router.get("/matches/{match_id}", response_model=MatchResult)
def read_match(match_id: str, owner: Caller, services: Work):
    stored = services.analyses.get_match(owner.id, identifier(match_id, "match_not_found"))
    if stored is None:
        raise ApiError(404, "match_not_found", "No match with this identifier.")
    return match_out(stored)
