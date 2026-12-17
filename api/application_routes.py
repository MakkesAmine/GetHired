"""The addresses of the followed applications: for accounts only."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from api.auth import Owner, current_account
from api.db.applications import NoSuchMatch, TooMany
from api.errors import ApiError
from api.routes import Work, identifier
from api.schemas import (
    ApplicationIn,
    ApplicationList,
    ApplicationOut,
    ApplicationPatch,
    ApplicationStats,
    ApplicationSummary,
)

router = APIRouter(prefix="/api/applications")
Account = Annotated[Owner, Depends(current_account)]


def refused(error: Exception) -> ApiError:
    if isinstance(error, TooMany):
        return ApiError(409, "too_many_applications", "Remove some applications before adding more.")
    return ApiError(404, "match_not_found", "No comparison with this identifier.")


def one(services, owner: Owner, application_id: UUID) -> ApplicationOut:
    found = services.applications.get(owner.id, application_id)
    if found is None:
        raise ApiError(404, "application_not_found", "No application with this identifier.")
    return ApplicationOut(**found)


@router.get("", response_model=ApplicationList)
def list_applications(owner: Account, services: Work):
    return ApplicationList(items=[ApplicationSummary(**row) for row in services.applications.all_of(owner.id)])


@router.get("/stats", response_model=ApplicationStats)
def statistics(owner: Account, services: Work):
    return ApplicationStats(**services.applications.stats(owner.id, today=services.clock().date()))


@router.post("", status_code=201, response_model=ApplicationOut)
def add(body: ApplicationIn, response: Response, owner: Account, services: Work):
    try:
        created = services.applications.create(owner.id, body.model_dump(), now=services.clock())
    except (TooMany, NoSuchMatch) as error:
        raise refused(error) from None
    response.headers["Location"] = f"/api/applications/{created}"
    return one(services, owner, created)


@router.get("/{application_id}", response_model=ApplicationOut)
def read(application_id: str, owner: Account, services: Work):
    return one(services, owner, identifier(application_id, "application_not_found"))


@router.patch("/{application_id}", response_model=ApplicationOut)
def change(application_id: str, body: ApplicationPatch, owner: Account, services: Work):
    target = identifier(application_id, "application_not_found")
    try:
        found = services.applications.change(owner.id, target, body.model_dump(exclude_unset=True), now=services.clock())
    except NoSuchMatch as error:
        raise refused(error) from None
    if not found:
        raise ApiError(404, "application_not_found", "No application with this identifier.")
    return one(services, owner, target)


@router.delete("/{application_id}", status_code=204)
def remove(application_id: str, owner: Account, services: Work):
    if not services.applications.delete(owner.id, identifier(application_id, "application_not_found")):
        raise ApiError(404, "application_not_found", "No application with this identifier.")
