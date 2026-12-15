"""What every answer carries: a request number, and the marks of a private answer."""

from fastapi import FastAPI, Request
from starlette.responses import JSONResponse, Response

from api.db.ids import uuid7


def private(response: Response, request_id: str | None) -> Response:
    """The answers hold a person's data: no cache keeps them, and no browser guesses their type."""
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    if request_id:
        response.headers["X-Request-ID"] = request_id
    return response


def install_middleware(app: FastAPI) -> None:
    @app.middleware("http")
    async def numbered(request: Request, call_next):
        request_id = uuid7().hex
        request.state.request_id = request_id
        return private(await call_next(request), request_id)


class BodyTooLarge(Exception):
    pass


class BodyLimit:
    """Stops a request that is too big before it is read, and while it is read.

    The header is believed only to refuse early: the bytes that really arrive are counted too, so
    a lie in the header, or no header at all, buys nothing.
    """

    def __init__(self, app, limits: dict[str, int], default: int):
        self.app, self.limits, self.default = app, limits, default

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = self.limits.get(scope["path"], self.default)
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            return await self._refuse(scope, receive, send)
        received = 0

        async def counted():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b"")) if message["type"] == "http.request" else 0
            if received > limit:
                raise BodyTooLarge
            return message

        try:
            await self.app(scope, counted, send)
        except BodyTooLarge:
            await self._refuse(scope, receive, send)

    async def _refuse(self, scope, receive, send):
        request_id = uuid7().hex
        code = "file_too_large" if scope["path"] == "/api/cv" else "request_too_large"
        error = {"code": code, "message": "The request is too big.", "requestId": request_id}
        await private(JSONResponse({"error": error}, 413), request_id)(scope, receive, send)
