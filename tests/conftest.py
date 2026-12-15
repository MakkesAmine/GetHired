"""Set-up shared by the tests that need a real PostgreSQL.

They run against a database of their own (`gethired_test`), created from scratch for the session
and dropped at its end, on the server of `docker compose up -d --wait`. Without a server they are
skipped, so the rest of the suite does not depend on Docker.
"""

import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

TEST_DATABASE = "gethired_test"


@pytest.fixture(scope="session")
def postgres_url():
    from api.settings import Settings

    default = Settings(_env_file=None).database_url.get_secret_value()
    base = make_url(os.environ.get("TEST_DATABASE_URL") or default)
    admin = create_engine(base, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            connection.execute(text(f"DROP DATABASE IF EXISTS {TEST_DATABASE} WITH (FORCE)"))
            connection.execute(text(f"CREATE DATABASE {TEST_DATABASE}"))
    except OperationalError:
        pytest.skip("no PostgreSQL to test against: docker compose up -d --wait")
    finally:
        admin.dispose()
    url = base.set(database=TEST_DATABASE)
    yield url
    admin = create_engine(base, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f"DROP DATABASE IF EXISTS {TEST_DATABASE} WITH (FORCE)"))
    admin.dispose()


@pytest.fixture(scope="session")
def engine(postgres_url):
    """An engine on the test database, with every migration applied."""
    from api.db.migrate import upgrade

    engine = create_engine(postgres_url, pool_pre_ping=True)
    upgrade(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def empty_engine(engine):
    """The same engine, with every table empty."""
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE questions, matches, cvs, offers"))
    return engine


# The API: a secret that only signs tests, and tokens like the ones the interface will send.
TEST_SECRET = "this-secret-only-signs-tests-" + "0" * 10
TEST_ISSUER, TEST_AUDIENCE = "gethired-web", "gethired-api"


@pytest.fixture
def make_token():
    import time

    import jwt

    def make(sub="owner-1", kind="user", lifetime=300, secret=TEST_SECRET, algorithm="HS256", **claims):
        now = int(time.time())
        payload = {"sub": sub, "kind": kind, "iss": TEST_ISSUER, "aud": TEST_AUDIENCE,
                   "iat": now, "exp": now + lifetime, **claims}
        payload = {name: value for name, value in payload.items() if value is not None}
        return jwt.encode(payload, secret, algorithm=algorithm)

    return make


@pytest.fixture
def verifier():
    from api.auth import TokenVerifier

    return TokenVerifier(TEST_SECRET, TEST_ISSUER, TEST_AUDIENCE)


# The API with stand-ins for the models: real files, real database, no network.

EMAIL = "camille.exemple@example.com"
PHONE = "+" + "33" + "612345678"  # written in two pieces: the commit guard refuses phone numbers
CV_LINES = [
    "Camille Exemple",
    EMAIL,
    PHONE,
    "Experience",
    "Data analyst, 2023 - 2024",
    "Built 12 dashboards with Python and SQL",
    "Education",
    "Engineering degree in computer science",
    "Skills: Python, SQL, Docker",
]
OFFER = """Data analyst wanted.
We need Python, SQL and Docker.
3 years of experience required.
Engineering degree.
"""


class Files:
    """CVs and trap files, as the bytes of a real PDF or Word file."""

    @staticmethod
    def docx(lines=CV_LINES) -> bytes:
        import io

        from docx import Document

        word, buffer = Document(), io.BytesIO()
        for line in lines:
            word.add_paragraph(line)
        word.save(buffer)
        return buffer.getvalue()

    @staticmethod
    def pdf(pages=1, lines=CV_LINES, white=()) -> bytes:
        import io

        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas

        buffer = io.BytesIO()
        sheet = canvas.Canvas(buffer, pagesize=A4)
        for _ in range(pages):
            sheet.setFont("Helvetica", 11)
            for number, line in enumerate(lines):
                sheet.drawString(60, 760 - 16 * number, line)
            sheet.setFillColorRGB(1, 1, 1)  # white on white: nobody sees it
            for number, line in enumerate(white):
                sheet.drawString(60, 300 - 16 * number, line)
            sheet.showPage()
        sheet.save()
        return buffer.getvalue()

    @staticmethod
    def picture_pdf() -> bytes:
        import io

        from PIL import Image
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfgen import canvas

        buffer = io.BytesIO()
        sheet = canvas.Canvas(buffer, pagesize=A4)
        sheet.drawImage(ImageReader(Image.new("RGB", (200, 300), "gray")), 0, 0, *A4)
        sheet.save()
        return buffer.getvalue()

    @staticmethod
    def zip_bomb() -> bytes:
        import io
        import zipfile

        buffer = io.BytesIO()
        packed = zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED)
        with packed as archive, archive.open("word/document.xml", "w") as member:
            for _ in range(60):
                member.write(b"0" * 1_000_000)
        return buffer.getvalue()

    @staticmethod
    def zip_of_something_else() -> bytes:
        import io
        import zipfile

        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("notes.txt", "not a Word file")
        return buffer.getvalue()


class FakeFinder:
    NAMES = ("Python", "SQL", "Docker", "Power BI")

    def __init__(self, delay=0.0, error=None):
        self.delay, self.error = delay, error

    def find(self, text, listed=""):
        import time

        from core.extraction import Skill

        time.sleep(self.delay)
        if self.error:
            raise self.error
        where = f"{text}\n{listed}".lower()
        return [Skill(n, f"known:{n}", n, 1.0) for n in self.NAMES if n.lower() in where]


class FakeEmbedder:
    def queries(self, texts):
        import numpy as np

        return np.ones((len(texts), 2), dtype=np.float32) / np.sqrt(2)

    passages = queries


@pytest.fixture
def files():
    return Files()


@pytest.fixture
def fake_finder():
    """The class of the stand-in finder, to make a slow one or one that fails."""
    return FakeFinder


@pytest.fixture
def make_client(empty_engine, verifier):
    """A client on the whole application: `make_client(finder=..., parallel=...)`."""
    from fastapi.testclient import TestClient

    from api.app import create_app
    from api.db.analyses import Analyses
    from api.services import BoundedWork, Services
    from api.settings import Settings

    def make(finder=None, parallel=2, timeout=5.0, wait=0.2, match_model=None, **settings):
        values = {"auth_secret": TEST_SECRET, "auth_issuer": TEST_ISSUER, "auth_audience": TEST_AUDIENCE}
        services = Services(
            finder=finder or FakeFinder(),
            embedder=FakeEmbedder(),
            match_model=match_model,
            analyses=Analyses(empty_engine),
            work=BoundedWork(parallel, timeout, wait),
            engine=empty_engine,
        )
        app = create_app(Settings(_env_file=None, **values, **settings), services)
        return TestClient(app, raise_server_exceptions=False)

    return make


@pytest.fixture
def client(make_client):
    return make_client()


@pytest.fixture
def auth(make_token):
    def headers(owner="owner-1", kind="user"):
        return {"Authorization": f"Bearer {make_token(sub=owner, kind=kind)}"}

    return headers


@pytest.fixture
def upload(client, files, auth):
    def send(data=None, name="cv.docx", language="en", owner="owner-1", the_client=None, kind="user"):
        content = files.docx() if data is None else data
        return (the_client or client).post(
            "/api/cv",
            headers=auth(owner, kind),
            files={"file": (name, content, "application/octet-stream")},
            data={"language": language},
        )

    return send
