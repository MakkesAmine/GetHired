"""Cover letters: for accounts, written from their CV and an offer, kept until removed.

The model receives the offer and lines of the CV, both already masked; the contact details of the
profile are added only when a file is made.
"""

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from api.auth import Owner, current_account
from api.db.letters import StoredLetter, TooManyLetters
from api.errors import ApiError
from api.limits import limited
from api.routes import Work, identifier
from api.schemas import LetterIn, LetterList, LetterOut, LetterPatch, LetterSummary
from api.writing import run_writing
from core.documents import Header, letter_docx, letter_pdf
from core.letter import write_letter

router = APIRouter(prefix="/api/letters")
Account = Annotated[Owner, Depends(current_account)]
FEATURE = "letters"
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
          "novembre", "décembre"]


def out(stored: StoredLetter) -> LetterOut:
    return LetterOut(**asdict(stored))


def refused() -> ApiError:
    return ApiError(409, "too_many_letters", "Remove some letters before writing more.")


def one(services, owner: Owner, letter_id: str) -> StoredLetter:
    stored = services.letters.get(owner.id, identifier(letter_id, "letter_not_found"))
    if stored is None:
        raise ApiError(404, "letter_not_found", "No letter with this identifier.")
    return stored


@router.post("", status_code=201, response_model=LetterOut, dependencies=[limited("writing")])
def create(body: LetterIn, request: Request, response: Response, owner: Account, services: Work):
    cv = services.analyses.get_cv(owner.id, body.cv_id)
    if cv is None:
        raise ApiError(404, "cv_not_found", "No CV with this identifier.")
    offer = services.analyses.get_offer(owner.id, body.offer_id)
    if offer is None:
        raise ApiError(404, "offer_not_found", "No offer with this identifier.")
    try:
        services.letters.room_for(owner.id)
    except TooManyLetters:
        raise refused() from None

    settings = request.app.state.settings
    with services.running.claim(f"letter:{cv.id}:{offer.id}") as free:
        if not free:
            raise ApiError(409, "already_running", "This letter is being written.")

        def write_it(write, models, may_repair):
            return write_letter(cv_text=cv.text, offer_text=offer.text, company=body.company, title=body.title,
                                language=body.language, tone=body.tone, write=write, find_skills=models.find,
                                embed=models, may_repair=may_repair), write.model

        letter, model = run_writing(services, settings, owner.id, FEATURE, settings.writing_letters_per_person,
                                    write_it)
        checks = [{"sentence": s.text, "reasons": [{"kind": r.kind, "found": r.found} for r in s.reasons]}
                  for paragraph in letter.paragraphs for s in paragraph if s.status == "to_check"]
        try:
            stored = services.letters.create(
                owner.id, company=body.company, title=body.title, language=body.language, tone=body.tone,
                body=letter.body[:6000], checks=checks, removed=letter.removed, model=model,
            )
        except TooManyLetters:
            raise refused() from None
    response.headers["Location"] = f"/api/letters/{stored.id}"
    return out(stored)


@router.get("", response_model=LetterList)
def list_letters(owner: Account, services: Work):
    return LetterList(items=[LetterSummary(**asdict(letter)) for letter in services.letters.all_of(owner.id)])


@router.get("/{letter_id}", response_model=LetterOut)
def read(letter_id: str, owner: Account, services: Work):
    return out(one(services, owner, letter_id))


@router.patch("/{letter_id}", response_model=LetterOut)
def change(letter_id: str, body: LetterPatch, owner: Account, services: Work):
    stored = services.letters.change(owner.id, identifier(letter_id, "letter_not_found"),
                                     body.model_dump(exclude_unset=True))
    if stored is None:
        raise ApiError(404, "letter_not_found", "No letter with this identifier.")
    return out(stored)


@router.delete("/{letter_id}", status_code=204)
def remove(letter_id: str, owner: Account, services: Work):
    if not services.letters.delete(owner.id, identifier(letter_id, "letter_not_found")):
        raise ApiError(404, "letter_not_found", "No letter with this identifier.")
    return Response(status_code=204)


def _dated(services, language: str) -> str:
    today = services.clock().date()
    if language == "fr":
        return f"Le {'1er' if today.day == 1 else today.day} {MONTHS[today.month - 1]} {today.year}"
    return f"{today.day} {today.strftime('%B %Y')}"


def _file(services, owner: Owner, letter_id: str, render, media: str, name: str) -> Response:
    stored = one(services, owner, letter_id)
    header = Header(**{("name" if key == "full_name" else key): value
                       for key, value in asdict(services.profiles.get(owner.id)).items()})
    content = render(header, _dated(services, stored.language), stored.company, stored.title, stored.language,
                     stored.body)
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/{letter_id}/pdf", dependencies=[limited("documents")])
def download_pdf(letter_id: str, owner: Account, services: Work):
    return _file(services, owner, letter_id, letter_pdf, "application/pdf", "gethired-letter.pdf")


@router.get("/{letter_id}/docx", dependencies=[limited("documents")])
def download_docx(letter_id: str, owner: Account, services: Work):
    return _file(services, owner, letter_id, letter_docx, WORD, "gethired-letter.docx")
