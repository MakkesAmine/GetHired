"""What every answer carries: a request number, and the marks of a private answer."""

from fastapi import FastAPI, Request
from starlette.responses import JSONResponse, Response

from api.db.ids import uuid7

# On every answer. The API only speaks JSON and event streams: nothing in it is ever a page, so
# nothing may be shown, framed, scripted or cached, and a browser that reaches it is told so.
SECURITY_HEADERS = {
    "Cache-Control": "no-store",  # the answers hold a person's data: no cache keeps them
    "X-Content-Type-Options": "nosniff",  # and no browser guesses their type
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "Cross-Origin-Resource-Policy": "same-origin",
}
DOCUMENTATION_PAGES = ("/docs", "/redoc")  # when asked for (API_DOCS), they are pages: no CSP


def private(response: Response, request_id: str | None, page: bool = False) -> Response:
    for name, value in SECURITY_HEADERS.items():
        if not (page and name == "Content-Security-Policy"):
            response.headers[name] = value
    if request_id:
        response.headers["X-Request-ID"] = request_id
    return response


def install_middleware(app: FastAPI) -> None:
    @app.middleware("http")
    async def numbered(request: Request, call_next):
        request_id = uuid7().hex
        request.state.request_id = request_id
        page = request.url.path in DOCUMENTATION_PAGES
        return private(await call_next(request), request_id, page)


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
