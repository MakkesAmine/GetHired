"""One shape for every error: {"error": {"code", "message", "details"?, "requestId"}}.

The `code` is stable: a client can branch on it. The `message` is for people. A mistake of the
caller (4xx) says what to change; a mistake of ours (500) says nothing but the request number, and
the log has the rest: the type of the error and where it happened, never its message, which can
hold the text of a CV.
"""

import logging
import traceback
from http import HTTPStatus
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from api.middleware import private

log = logging.getLogger("api")

NAMED = {404: ("not_found", "This address does not exist."),
         405: ("method_not_allowed", "This method is not allowed here.")}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details=None, headers=None):
        super().__init__(code)
        self.status, self.code, self.message = status, code, message
        self.details, self.headers = details, headers


def reply(request: Request, status: int, code: str, message: str, details=None, headers=None):
    error = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    request_id = getattr(request.state, "request_id", None)
    error["requestId"] = request_id
    return private(JSONResponse({"error": error}, status, headers), request_id)


def _where(error: BaseException) -> str:
    """The last place of our own code the error went through, without its message."""
    frames = traceback.extract_tb(error.__traceback__)
    ours = [frame for frame in frames if "site-packages" not in frame.filename]
    frame = (ours or frames or [None])[-1]
    return f"{Path(frame.filename).name}:{frame.lineno}" if frame else "?"


def install_errors(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def known(request: Request, error: ApiError):
        return reply(request, error.status, error.code, error.message, error.details, error.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError):
        # What was sent is not repeated: it can be the text of a CV.
        details = [
            {"field": ".".join(map(str, item["loc"][1:])) or str(item["loc"][0]),
             "code": item["type"], "message": item["msg"]}
            for item in error.errors()
        ]
        return reply(request, 422, "validation_error", "The request is not valid.", details)

    @app.exception_handler(StarletteHTTPException)
    async def http(request: Request, error: StarletteHTTPException):
        code, message = NAMED.get(error.status_code, (f"http_{error.status_code}", ""))
        message = message or HTTPStatus(error.status_code).phrase
        return reply(request, error.status_code, code, message, headers=error.headers)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, error: Exception):
        request_id = getattr(request.state, "request_id", "-")
        log.error("unexpected %s at %s (request %s)", type(error).__name__, _where(error), request_id)
        return reply(request, 500, "internal_error", "Something went wrong on our side.")
