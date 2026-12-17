"""The proposals for the weak lines of a CV: for accounts, counted against the free quota.

Asking is the only thing that calls the model; what it proposes is kept with the CV, so asking again
costs nothing. Only the lines of the CV go to the model, already masked: never the contact details
of the account.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from api.auth import Owner, current_account
from api.db.rewrites import LineNotFound, NothingToAccept, StoredRewrite
from api.errors import ApiError
from api.limits import limited
from api.routes import Work, identifier
from api.schemas import LineChoice, RewriteOut
from api.writing import run_writing
from core.rewrite import rewrite, weak_lines

router = APIRouter(prefix="/api")
Account = Annotated[Owner, Depends(current_account)]
FEATURE = "rewrites"


def out(stored: StoredRewrite) -> RewriteOut:
    return RewriteOut(id=stored.id, cv_id=stored.cv_id, model=stored.model, lines=stored.lines,
                      created_at=stored.created_at)


def _line(item) -> dict:
    return {"line": item.line, "problems": item.problems, "suggestion": item.suggestion, "status": item.status,
            "reasons": [{"kind": reason.kind, "found": reason.found} for reason in item.reasons],
            "choice": None, "text": None}


@router.post("/cv/{cv_id}/rewrites", status_code=201, response_model=RewriteOut, dependencies=[limited("rewrites")])
def propose(cv_id: str, request: Request, response: Response, owner: Account, services: Work):
    cv = services.analyses.get_cv(owner.id, identifier(cv_id, "cv_not_found"))
    if cv is None:
        raise ApiError(404, "cv_not_found", "No CV with this identifier.")
    if kept := services.rewrites.for_cv(owner.id, cv.id):
        response.status_code = 200
        return out(kept)
    if services.writer is None:
        raise ApiError(503, "model_unavailable", "The writing model is not set up on this server.")
    if not weak_lines(cv.text):
        raise ApiError(409, "nothing_to_rewrite", "No line of this CV needs another wording.")

    settings = request.app.state.settings
    with services.running.claim(f"rewrites:{cv.id}") as free:
        if not free:
            raise ApiError(409, "already_running", "The proposals for this CV are being written.")

        def write_them(write, models, may_repair):
            items = rewrite(cv.text, write, models.find, may_repair=may_repair)
            return services.rewrites.save(owner.id, cv.id, write.model, [_line(item) for item in items])

        saved = run_writing(services, settings, owner.id, FEATURE, settings.writing_rewrites_per_person,
                            write_them)
    response.headers["Location"] = f"/api/cv/{cv.id}/rewrites"
    return out(saved)


@router.get("/cv/{cv_id}/rewrites", response_model=RewriteOut)
def read(cv_id: str, owner: Account, services: Work):
    kept = services.rewrites.for_cv(owner.id, identifier(cv_id, "rewrite_not_found"))
    if kept is None:
        raise ApiError(404, "rewrite_not_found", "No proposals for this CV.")
    return out(kept)


@router.patch("/rewrites/{rewrite_id}/lines/{index}", response_model=RewriteOut)
def choose(rewrite_id: str, index: int, body: LineChoice, owner: Account, services: Work):
    try:
        found = services.rewrites.choose(owner.id, identifier(rewrite_id, "rewrite_not_found"), index,
                                         body.choice, body.text or None)
    except LineNotFound:
        raise ApiError(404, "line_not_found", "No line with this number.") from None
    except NothingToAccept:
        raise ApiError(422, "nothing_to_accept", "There is no sentence to accept for this line.") from None
    if found is None:
        raise ApiError(404, "rewrite_not_found", "No proposals with this identifier.")
    return out(found)


@router.delete("/rewrites/{rewrite_id}", status_code=204)
def remove(rewrite_id: str, owner: Account, services: Work):
    if not services.rewrites.delete(owner.id, identifier(rewrite_id, "rewrite_not_found")):
        raise ApiError(404, "rewrite_not_found", "No proposals with this identifier.")
    return Response(status_code=204)
