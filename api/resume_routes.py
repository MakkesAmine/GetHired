"""CVs written in the app: saved, scored while they are written, downloaded, or filled from an
existing CV (by the model, then reviewed by the person before anything is saved).
"""

import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile

from api.auth import Owner, current_account
from api.db.resumes import StoredResume, TooManyResumes, VersionConflict
from api.errors import ApiError
from api.limits import limited
from api.routes import REFUSALS, Work, identifier
from api.schemas import (
    AdaptIn,
    AdaptOut,
    DraftOut,
    FromCv,
    Language,
    MatchIn,
    MatchScoreOut,
    ResumeIn,
    ResumeList,
    ResumeOut,
    ResumeSave,
    ResumeSummary,
    ScoreIn,
    ScoreOut,
)
from api.writing import Pooled, run_writing
from core.adapt import adapt, missing_skills
from core.documents import Header, resume_docx, resume_pdf
from core.importer import contacts_of, draft_from_text
from core.matching import hand_score, read_cv, signals
from core.messages import CATEGORIES, UNREADABLE
from core.offer import read_offer
from core.reading import MAX_BYTES, UnreadableDocument, read_document
from core.resume import PAPERS, Resume, blocks_of, line_checks, score_resume, text_of

router = APIRouter(prefix="/api/resumes")
Account = Annotated[Owner, Depends(current_account)]
FEATURE = "imports"
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def out(stored: StoredResume) -> ResumeOut:
    return ResumeOut(**asdict(stored))


def header_of(services, owner: Owner) -> Header:
    profile = asdict(services.profiles.get(owner.id))
    return Header(name=profile.pop("full_name"), **profile)


def one(services, owner: Owner, resume_id: str) -> StoredResume:
    stored = services.resumes.get(owner.id, identifier(resume_id, "resume_not_found"))
    if stored is None:
        raise ApiError(404, "resume_not_found", "No CV with this identifier.")
    return stored


def _values(body: ResumeIn) -> dict:
    return {"name": body.name, "language": body.language, "country": body.country, "data": body.data.model_dump()}


@router.get("", response_model=ResumeList)
def list_resumes(owner: Account, services: Work):
    return ResumeList(items=[ResumeSummary(**asdict(r)) for r in services.resumes.all_of(owner.id)])


@router.post("", status_code=201, response_model=ResumeOut)
def create(body: ResumeIn, response: Response, owner: Account, services: Work):
    try:
        stored = services.resumes.create(owner.id, **_values(body))
    except TooManyResumes:
        raise ApiError(409, "too_many_resumes", "Remove some CVs before adding more.") from None
    response.headers["Location"] = f"/api/resumes/{stored.id}"
    return out(stored)


@router.post("/score", response_model=ScoreOut, dependencies=[limited("score")])
def score(body: ScoreIn, owner: Account, services: Work):
    """The note of a CV being written, with what each work line is missing. Nothing is saved."""
    models, header = Pooled(services), header_of(services, owner)
    report = score_resume(body.data, header, body.language, models.find)
    return ScoreOut(
        score=report.total,
        categories=[{"name": name, "label": CATEGORIES[name][body.language], "points": points, "maximum": most}
                    for name, (points, most) in report.category_scores().items()],
        advice=report.advice(body.language),
        lines=[asdict(check) for check in line_checks(body.data)],
        blocks=[{"kind": kind, "text": text} for kind, text in blocks_of(body.data, header, body.language)],
    )


def _draft(services, settings, owner: Owner, text: str, contacts: dict) -> DraftOut:
    """One call to the model; the result is checked against the text and not saved."""
    with services.running.claim(f"import:{owner.id}") as free:
        if not free:
            raise ApiError(409, "already_running", "A CV is being read.")
        draft = run_writing(services, settings, owner.id, FEATURE, settings.writing_imports_per_person,
                            lambda write, models, may_repair: draft_from_text(text, write))
    return DraftOut(data=draft.resume, contacts=contacts, checks=[asdict(check) for check in draft.checks],
                    omitted=draft.omitted)


NO_CONTACTS = {"full_name": "", "email": "", "phone": "", "links": []}


@router.post("/from-cv", response_model=DraftOut, dependencies=[limited("writing")])
def from_cv(body: FromCv, request: Request, owner: Account, services: Work):
    cv = services.analyses.get_cv(owner.id, body.cv_id)
    if cv is None:
        raise ApiError(404, "cv_not_found", "No CV with this identifier.")
    # The stored text is already masked: there are no contact details to read from it.
    return _draft(services, request.app.state.settings, owner, cv.text, NO_CONTACTS)


def _read(data: bytes):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "upload"
        path.write_bytes(data)
        return read_document(path)


@router.post("/import", response_model=DraftOut, dependencies=[limited("writing")])
def import_file(request: Request, owner: Account, services: Work, file: Annotated[UploadFile, File()],
                language: Annotated[Language, Form()] = "fr"):
    data = file.file.read(MAX_BYTES + 1)
    try:
        if len(data) > MAX_BYTES:
            raise UnreadableDocument("too_large")
        document = services.work.run(_read, data)
    except UnreadableDocument as error:
        status, code = REFUSALS[error.reason]
        raise ApiError(status, code, UNREADABLE[error.reason][language]) from None
    if document.scanned:
        raise ApiError(422, "scanned_file", "This file is a picture: there is no text to read.")
    return _draft(services, request.app.state.settings, owner, document.text, contacts_of(document.text))


@router.post("/adapt", response_model=AdaptOut, dependencies=[limited("writing")])
def adapt_to_offer(body: AdaptIn, request: Request, owner: Account, services: Work):
    """Changes to accept one by one; nothing is saved."""
    settings = request.app.state.settings
    with services.running.claim(f"adapt:{owner.id}") as free:
        if not free:
            raise ApiError(409, "already_running", "A CV is being adapted.")
        adaptation = run_writing(
            services, settings, owner.id, "adaptations", settings.writing_adaptations_per_person,
            lambda write, models, may_repair: adapt(
                resume=body.data, offer_text=body.offer_text, company=body.company, title=body.title,
                language=body.language, write=write, find_skills=models.find),
        )
    return AdaptOut(changes=[asdict(change) | {"groups": [g.model_dump() for g in change.groups]}
                             for change in adaptation.changes],
                    missing=adaptation.missing, refused=adaptation.refused)


@router.post("/match", response_model=MatchScoreOut, dependencies=[limited("score")])
def match_score(body: MatchIn, owner: Account, services: Work):
    """How the CV being written answers the offer, by the written rules of the match score."""
    models = Pooled(services)
    cv = read_cv(text_of(blocks_of(body.data, Header(), body.language)), models, models.passages)
    offer = read_offer(body.offer_text, models, models.queries)
    return MatchScoreOut(score=hand_score(signals(cv, offer)),
                         missing=missing_skills(body.data, body.offer_text, models.find, body.language))


@router.get("/{resume_id}", response_model=ResumeOut)
def read(resume_id: str, owner: Account, services: Work):
    return out(one(services, owner, resume_id))


@router.put("/{resume_id}", response_model=ResumeOut)
def save(resume_id: str, body: ResumeSave, owner: Account, services: Work):
    try:
        stored = services.resumes.save(owner.id, identifier(resume_id, "resume_not_found"), body.version,
                                       **_values(body))
    except VersionConflict:
        raise ApiError(409, "version_conflict", "This CV was changed elsewhere: reload it.") from None
    if stored is None:
        raise ApiError(404, "resume_not_found", "No CV with this identifier.")
    return out(stored)


@router.delete("/{resume_id}", status_code=204)
def remove(resume_id: str, owner: Account, services: Work):
    if not services.resumes.delete(owner.id, identifier(resume_id, "resume_not_found")):
        raise ApiError(404, "resume_not_found", "No CV with this identifier.")
    return Response(status_code=204)


def _file(services, owner: Owner, resume_id: str, render, media: str, name: str) -> Response:
    stored = one(services, owner, resume_id)
    header = header_of(services, owner)
    blocks = blocks_of(Resume.model_validate(stored.data), header, stored.language)
    content = render(header, blocks, stored.language, PAPERS[stored.country])
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/{resume_id}/pdf", dependencies=[limited("documents")])
def download_pdf(resume_id: str, owner: Account, services: Work):
    return _file(services, owner, resume_id, resume_pdf, "application/pdf", "gethired-cv.pdf")


@router.get("/{resume_id}/docx", dependencies=[limited("documents")])
def download_docx(resume_id: str, owner: Account, services: Work):
    return _file(services, owner, resume_id, resume_docx, WORD, "gethired-cv.docx")
