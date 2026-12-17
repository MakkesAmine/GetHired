"""Limits of use: how many CVs, offers, comparisons and quizzes an owner, and an address, may ask for
in an hour.

Two limits, because one is not enough: guests cost nothing to make (each visit can be a new
owner), so a limit per owner alone stops nobody who means harm. The address that the interface saw
is the one that holds them together. A refusal says how long to wait. Reading is never limited.
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

from api.auth import Owner, current_owner
from api.errors import ApiError
from api.store import Store

WINDOW_SECONDS = 3600


@dataclass(frozen=True)
class Rule:
    per_owner: int
    per_address: int
    window_seconds: int = WINDOW_SECONDS


def rules_from(settings) -> dict[str, Rule]:
    """What each thing costs: the limits of the settings, an address being allowed a few owners."""
    factor = settings.limit_address_factor
    return {
        name: Rule(limit, limit * factor)
        for name, limit in (
            ("cv", settings.limit_cv),
            ("offers", settings.limit_offers),
            ("matches", settings.limit_matches),
            ("quizzes", settings.limit_quizzes),
            ("export", settings.limit_export),
            ("rewrites", settings.limit_rewrites),
            ("writing", settings.limit_writing),
            ("documents", settings.limit_documents),
            ("score", settings.limit_score),
        )
    }


class RateLimiter:
    def __init__(self, store: Store, rules: dict[str, Rule]):
        self.store, self.rules = store, rules

    def check(self, name: str, owner: Owner) -> None:
        rule = self.rules[name]
        scopes = [("owner", f"limit:{name}:owner:{owner.id}", rule.per_owner)]
        if owner.ip:
            scopes.append(("address", f"limit:{name}:address:{owner.ip}", rule.per_address))
        for scope, key, limit in scopes:
            count, left = self.store.hit(key, rule.window_seconds)
            if count > limit:
                raise ApiError(
                    429, "rate_limited", "Too many requests: try again later.",
                    details={"scope": scope, "limit": limit}, headers={"Retry-After": str(left)},
                )


def limited(name: str):
    """A dependency for an address that costs something: `dependencies=[limited("cv")]`."""

    def check(request: Request, owner: Annotated[Owner, Depends(current_owner)]) -> None:
        request.app.state.services.limiter.check(name, owner)

    return Depends(check)
