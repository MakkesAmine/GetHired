"""Writes the OpenAPI description of the API to web/openapi.json, from which the interface generates its types.

    .venv/Scripts/python.exe scripts/export_openapi.py

Nothing is started: the routers are mounted on an empty application, no database and no model is needed.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # so that it runs from anywhere, without installing the project

from fastapi import FastAPI

from api.account_routes import router as account_router
from api.application_routes import router as application_router
from api.letter_routes import router as letter_router
from api.quiz_routes import router as quiz_router
from api.resume_routes import router as resume_router
from api.rewrite_routes import router as rewrite_router
from api.routes import router


def main() -> None:
    app = FastAPI(title="GetHired API")
    app.include_router(router)
    app.include_router(quiz_router)
    app.include_router(account_router)
    app.include_router(application_router)
    app.include_router(rewrite_router)
    app.include_router(letter_router)
    app.include_router(resume_router)
    schema = app.openapi()
    # The address of the adoption is for the server of the interface, never for a browser: not in its types.
    schema["paths"].pop("/api/me/adopt", None)
    target = ROOT / "web" / "openapi.json"
    target.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{len(schema['paths'])} addresses written to {target.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
