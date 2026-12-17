"""What belongs to an account: the contact details, and erasing everything at once."""

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from api.auth import Owner, current_account, current_owner
from api.db.profiles import Profile
from api.export import export_of
from api.limits import limited
from api.routes import Work
from api.schemas import AllDataCounts, EverythingErased, ProfileIn, ProfileOut

router = APIRouter(prefix="/api")

Account = Annotated[Owner, Depends(current_account)]
Caller = Annotated[Owner, Depends(current_owner)]


@router.get("/profile", response_model=ProfileOut)
def read_profile(owner: Account, services: Work):
    return ProfileOut(**asdict(services.profiles.get(owner.id)))


@router.put("/profile", response_model=ProfileOut)
def save_profile(body: ProfileIn, owner: Account, services: Work):
    return ProfileOut(**asdict(services.profiles.save(owner.id, Profile(**body.model_dump()))))


@router.get("/me/export", dependencies=[limited("export")])
def download_my_data(owner: Account, services: Work):
    """Everything that is kept, in one file (the right to take your data with you)."""
    return JSONResponse(export_of(services, owner.id),
                        headers={"Content-Disposition": 'attachment; filename="gethired-data.json"'})


@router.delete("/me/all", response_model=EverythingErased)
def erase_everything(owner: Caller, services: Work):
    """Everything kept about this person, what expires and what does not: asked when an account is deleted."""
    deleted = services.analyses.erase(owner.id)
    deleted["profiles"] = services.profiles.erase(owner.id)
    deleted["applications"] = services.applications.erase(owner.id)
    deleted["letters"] = services.letters.erase(owner.id)
    deleted["resumes"] = services.resumes.erase(owner.id)
    services.usage.erase(owner.id)  # the rewrites went with the CVs; the total of the day stays
    return EverythingErased(deleted=AllDataCounts(**deleted))
