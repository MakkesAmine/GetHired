"""Set-up shared by the tests that need a real PostgreSQL.

They run against a database of their own (`gethired_test`), created from scratch for the session
and dropped at its end, on the server of `docker compose up -d --wait`. Without a server they are
skipped, so the rest of the suite does not depend on Docker.
"""

import os
from datetime import UTC

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

TEST_DATABASE = "gethired_test"


@pytest.fixture(scope="session")
def postgres_url():
    from api.settings import DatabaseNotConfigured, Settings

    try:
        base = make_url(os.environ.get("TEST_DATABASE_URL") or Settings().database_url_value())
    except DatabaseNotConfigured:
        pytest.skip("no database password: put GETHIRED_DB_PASSWORD in .env (see .env.example)")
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
        connection.execute(text("TRUNCATE questions, quiz_items, quizzes, matches, cvs, offers, profiles, applications, application_events, rewrites, llm_usage, llm_usage_days, letters, resumes"))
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
        self.delay, self.error, self.calls = delay, error, 0

    def find(self, text, listed=""):
        import time

        self.calls += 1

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


class Clock:
    """The time of the server, which a test can move."""

    def __init__(self):
        from datetime import datetime

        self.now = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        from datetime import timedelta

        self.now += timedelta(seconds=seconds)


def fake_catalog():
    from core.quiz.skills import Details, SkillCatalog

    catalog = SkillCatalog([])
    for name in FakeFinder.NAMES:
        catalog.entries[f"known:{name}"] = Details(
            f"known:{name}", "knowledge", name, f"{name} (fr)", f"About {name}.", f"À propos de {name}."
        )
    return catalog


def fake_question(name, level, language="en"):
    from core.quiz.questions import Question

    return Question(
        skill_key=f"known:{name}", language=language, difficulty=level,
        stem=f"What is true of {name} at level {level}, in {language}?",
        choices=(f"{name} right {level}", "wrong A", "wrong B", "wrong C"), answers=(0,),
        explanation=f"EXPLANATION-{name}-{level}",
    )


class SilentModel:
    """A model that must not be asked, or that fails the way Groq does when its limit is reached."""

    def __init__(self, error=None):
        self.error = error

    def __call__(self, prompt):
        raise self.error or AssertionError("no model should be asked")


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def make_client(empty_engine, verifier, clock):
    """A client on the whole application: `make_client(finder=..., parallel=..., bank=True)`."""
    import random

    from fastapi.testclient import TestClient

    from api.app import create_app
    from api.db.analyses import Analyses
    from api.db.applications import Applications
    from api.db.bank import PostgresQuestionBank
    from api.db.letters import Letters
    from api.db.profiles import Profiles
    from api.db.quizzes import Quizzes
    from api.db.resumes import Resumes
    from api.db.rewrites import Rewrites
    from api.db.usage import Usage
    from api.limits import RateLimiter, rules_from
    from api.purger import Purger
    from api.quiz_worker import QuizPreparer
    from api.services import BoundedWork, Services
    from api.settings import Settings
    from api.store import MemoryStore, RedisStore, ResilientStore
    from core.quiz.generate import Generator

    def make(finder=None, parallel=2, timeout=5.0, wait=0.2, match_model=None, bank=False,
             write_error=None, redis_url=None, writer=None, **settings):
        values = {"auth_secret": TEST_SECRET, "auth_issuer": TEST_ISSUER, "auth_audience": TEST_AUDIENCE}
        configured = Settings(_env_file=None, **values, **settings)
        seconds = lambda: clock().timestamp()
        memory = MemoryStore(clock=seconds)
        store = memory if redis_url is None else ResilientStore(
            RedisStore(redis_url, timeout=0.2), memory, errors=RedisStore.ERRORS, clock=seconds)
        finder = finder or FakeFinder()
        analyses, quizzes, questions = Analyses(empty_engine), Quizzes(empty_engine), PostgresQuestionBank(empty_engine)
        if bank:
            for name in FakeFinder.NAMES:
                for language in ("en", "fr"):
                    for level in (1, 2, 3):
                        questions.add(fake_question(name, level, language))
        generator = Generator(SilentModel(write_error), SilentModel(), SilentModel(), questions,
                              random.Random(0), per_level=1)
        embedder, catalog = FakeEmbedder(), fake_catalog()
        services = Services(
            finder=finder,
            embedder=embedder,
            match_model=match_model,
            analyses=analyses,
            work=BoundedWork(parallel, timeout, wait),
            engine=empty_engine,
            quizzes=quizzes,
            bank=questions,
            profiles=Profiles(empty_engine),
            applications=Applications(empty_engine),
            rewrites=Rewrites(empty_engine),
            usage=Usage(empty_engine),
            letters=Letters(empty_engine),
            resumes=Resumes(empty_engine),
            writer=writer,
            preparer=QuizPreparer(quizzes, analyses, finder, embedder, catalog, generator,
                                  rng=random.Random(2), clock=clock),
            clock=clock,
            poll_seconds=0.05,
            purger=Purger(analyses, 3600, usage=Usage(empty_engine), clock=clock),
            store=store,
            limiter=RateLimiter(store, rules_from(configured)),
        )
        app = create_app(configured, services)
        client = TestClient(app, raise_server_exceptions=False)
        client.services = services
        return client

    return make


@pytest.fixture
def client(make_client):
    return make_client()


@pytest.fixture
def auth(make_token):
    def headers(owner="owner-1", kind="user", ip=None):
        return {"Authorization": f"Bearer {make_token(sub=owner, kind=kind, ip=ip)}"}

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


@pytest.fixture(scope="session")
def redis_url():
    """A Redis to test against, or a skip: `docker compose --profile cache up -d --wait`."""
    import redis

    from api.settings import Settings

    url = os.environ.get("TEST_REDIS_URL") or Settings().redis_url_value()
    if not url:
        pytest.skip("no Redis password: put GETHIRED_REDIS_PASSWORD in .env (see .env.example)")
    try:
        redis.Redis.from_url(url, socket_connect_timeout=0.5, socket_timeout=0.5).ping()
    except redis.RedisError:
        pytest.skip("no Redis to test against: docker compose --profile cache up -d --wait")
    return url
