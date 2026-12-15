"""Who is calling: the owner named by a short-lived token that the interface signs.

The browser only talks to the interface (Next.js), which holds the sessions. For each call to the
API it signs a token: who the owner is (`sub`), whether it is a guest or a registered user, for
whom it is meant (`aud`), who made it (`iss`) and for how long (`exp`, a few minutes). The API
checks the signature and the claims and trusts nothing else. Every refusal is a 401, so a caller
learns nothing from the reason, except that an expired token should be replaced.
"""

from dataclasses import dataclass
from typing import Literal

import jwt
from fastapi import Request

from api.errors import ApiError

ALGORITHM = "HS256"  # fixed here: the token does not get to choose how it is checked
MAX_TOKEN_CHARACTERS = 2048
MAX_LIFETIME_SECONDS = 900
MAX_OWNER_CHARACTERS = 128


@dataclass(frozen=True)
class Owner:
    id: str
    kind: Literal["guest", "user"]


def _refused(code: str, message: str) -> ApiError:
    return ApiError(401, code, message, headers={"WWW-Authenticate": "Bearer"})


class TokenVerifier:
    def __init__(self, secret: str, issuer: str, audience: str, leeway_seconds: int = 10):
        self.secret, self.issuer, self.audience, self.leeway = secret, issuer, audience, leeway_seconds

    def verify(self, token: str) -> Owner:
        if len(token) > MAX_TOKEN_CHARACTERS:
            raise _refused("invalid_token", "The token is not valid.")
        try:
            claims = jwt.decode(
                token,
                self.secret,
                algorithms=[ALGORITHM],
                audience=self.audience,
                issuer=self.issuer,
                leeway=self.leeway,
                options={"require": ["exp", "iat", "sub", "iss", "aud"]},
            )
        except jwt.ExpiredSignatureError:
            raise _refused("token_expired", "The token has expired: ask for another.") from None
        except jwt.InvalidTokenError:
            raise _refused("invalid_token", "The token is not valid.") from None
        owner, kind = claims["sub"], claims.get("kind", "guest")
        lifetime = claims["exp"] - claims["iat"]
        valid = (
            isinstance(owner, str)
            and 0 < len(owner) <= MAX_OWNER_CHARACTERS
            and kind in ("guest", "user")
            and 0 < lifetime <= MAX_LIFETIME_SECONDS
        )
        if not valid:
            raise _refused("invalid_token", "The token is not valid.")
        return Owner(owner, kind)


def current_owner(request: Request) -> Owner:
    """The dependency of every private address: no token, no entry."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise _refused("authentication_required", "Sign in to use this address.")
    return request.app.state.verifier.verify(token.strip())
