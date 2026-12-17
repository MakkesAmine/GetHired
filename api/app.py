"""The application: `uvicorn api.app:create_app --factory`.

Closed by default: no address without a token (except `health`), no documentation pages, no CORS
(the browser only talks to the interface, which talks to this API), and a refusal to start without
the secret that checks the tokens.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from api.account_routes import router as account_router
from api.application_routes import router as application_router
from api.auth import TokenVerifier
from api.errors import install_errors
from api.letter_routes import router as letter_router
from api.middleware import BodyLimit, install_middleware
from api.quiz_routes import router as quiz_router
from api.resume_routes import router as resume_router
from api.rewrite_routes import router as rewrite_router
from api.routes import router
from api.services import load_services
from api.settings import Settings, get_settings
from core.reading import MAX_BYTES

JSON_BODY_LIMIT = 200_000  # an offer is 20 000 characters at most
UPLOAD_LIMIT = MAX_BYTES + 100_000  # the file, and what wraps it in the request


class ConfigurationError(RuntimeError):
    """The server is set up in a way that cannot work or cannot be safe."""


def create_app(settings: Settings | None = None, services=None) -> FastAPI:
    settings = settings or get_settings()
    if settings.auth_secret is None:
        raise ConfigurationError("AUTH_SECRET is not set: the tokens of the interface cannot be checked")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if app.state.services is None:
            app.state.services = load_services(settings)
        preparer = app.state.services.preparer
        preparer.start()
        preparer.resume()  # the quizzes that were being prepared when the server stopped
        purger = app.state.services.purger
        if purger:
            purger.start()
        try:
            yield
        finally:
            preparer.stop()
            if purger:
                purger.stop()

    closed = {} if settings.api_docs else {"docs_url": None, "redoc_url": None, "openapi_url": None}
    app = FastAPI(title="GetHired API", version="0.1.0", lifespan=lifespan, **closed)
    app.state.settings, app.state.services = settings, services
    app.state.verifier = TokenVerifier(
        settings.auth_secret.get_secret_value(), settings.auth_issuer, settings.auth_audience
    )
    install_middleware(app)
    install_errors(app)
    app.add_middleware(BodyLimit, limits={"/api/cv": UPLOAD_LIMIT, "/api/resumes/import": UPLOAD_LIMIT},
                       default=JSON_BODY_LIMIT)
    app.include_router(router)
    app.include_router(account_router)
    app.include_router(application_router)
    app.include_router(quiz_router)
    app.include_router(rewrite_router)
    app.include_router(letter_router)
    app.include_router(resume_router)
    return app
