"""What the routes work with: the models, the database, and a limit on heavy work.

Reading a file and finding its skills take seconds of computer and a lot of memory. `BoundedWork`
lets a few jobs run at once, gives each a time to finish, and answers "busy" to the rest rather
than queueing without end. A job that is given up is not stopped (a thread cannot be), but it
keeps its place until it ends, so abandoned jobs can never pile up beyond the limit.
"""

import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.engine import Engine

from api.db.analyses import Analyses
from api.db.applications import Applications
from api.db.bank import PostgresQuestionBank
from api.db.letters import Letters
from api.db.profiles import Profiles
from api.db.quizzes import Quizzes
from api.db.resumes import Resumes
from api.db.rewrites import Rewrites
from api.db.usage import Usage
from api.errors import ApiError
from api.limits import RateLimiter, rules_from
from api.purger import Purger
from api.quiz_worker import QuizPreparer
from api.store import MemoryStore, RedisStore, ResilientStore, Store


class BoundedWork:
    def __init__(self, parallel: int, timeout: float, wait_for_a_place: float = 1.0):
        self._pool = ThreadPoolExecutor(max_workers=parallel, thread_name_prefix="work")
        self._places = threading.BoundedSemaphore(parallel)
        self.timeout, self.wait_for_a_place = timeout, wait_for_a_place

    def run(self, job, *arguments, wait_for: float | None = None):
        if not self._places.acquire(timeout=self.wait_for_a_place if wait_for is None else wait_for):
            raise ApiError(503, "busy", "The server is busy: try again in a moment.",
                           headers={"Retry-After": "5"})

        def guarded():
            try:
                return job(*arguments)
            finally:
                self._places.release()

        try:
            future = self._pool.submit(guarded)
        except BaseException:
            self._places.release()
            raise
        done, _ = wait([future], timeout=self.timeout)
        if not done:
            raise ApiError(422, "reading_timeout", "This took too long to read: try a simpler file.")
        return future.result()


class OneAtATime:
    """The same costly thing is not started twice at once: a double click pays once."""

    def __init__(self):
        self._lock, self._keys = threading.Lock(), set()

    @contextmanager
    def claim(self, key: str):
        with self._lock:
            free = key not in self._keys
            self._keys.add(key)
        try:
            yield free
        finally:
            if free:
                with self._lock:
                    self._keys.discard(key)


def short_waits(seconds: float) -> None:
    """A request cannot wait out the model's limit: the interface gives up after a minute."""
    from core.llm import LlmQuota

    if seconds > 10:
        raise LlmQuota(f"asked to wait {seconds} seconds")
    time.sleep(seconds)


@dataclass
class Services:
    finder: Any  # find(text, listed="") -> skills
    embedder: Any  # queries(texts), passages(texts) -> vectors
    match_model: Any | None  # score(signals) -> rank, or None
    analyses: Analyses
    work: BoundedWork
    engine: Engine
    quizzes: Quizzes
    bank: PostgresQuestionBank
    profiles: Profiles
    applications: Applications
    rewrites: Rewrites
    usage: Usage
    letters: Letters
    resumes: Resumes
    preparer: QuizPreparer
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    poll_seconds: float = 1.0  # how often the live progress of a quiz looks at the database
    stream_limit_seconds: float = 900.0  # a live progress that has gone on this long is closed
    purger: Purger | None = None
    store: Store = field(default_factory=MemoryStore)  # counters and cached answers
    limiter: RateLimiter | None = None
    writer: Callable[[str], str] | None = None  # the writing model; None without a key
    running: OneAtATime = field(default_factory=OneAtATime)


def load_services(settings) -> Services:
    """The real models and database. Slow (the models weigh about 3 GB): done once, at start."""
    import random

    from sqlalchemy import create_engine

    from core.llm import PROVIDERS, LlmNotReady, LlmQuota, connect
    from core.match_model import MatchModel
    from core.models import MODELS, load_finder
    from core.quiz import questions as q
    from core.quiz.generate import Generator
    from core.quiz.skills import SkillCatalog

    finder, embedder = load_finder()
    folder = MODELS / "matching"
    engine = create_engine(settings.database_url_value(), pool_pre_ping=True)
    analyses, quizzes, bank = Analyses(engine), Quizzes(engine), PostgresQuestionBank(engine)

    def quiet(error):
        def refuse(prompt):  # no key: questions can only come from the bank
            raise LlmQuota(f"the language model is not available: {error}")

        return refuse

    provider = PROVIDERS["groq"]
    try:
        write = connect("groq", schema=q.QUESTION_SCHEMA, temperature=0.7)
        solve = connect("groq", model=provider["check_model"], schema=q.SOLUTION_SCHEMA)
        review = connect("groq", model=provider["check_model"], schema=q.REVIEW_SCHEMA)
        critic = connect("groq", schema=q.CRITIC_SCHEMA, **provider["critic"])
    except LlmNotReady as missing:
        write = solve = review = quiet(missing)
        critic = None
    generator = Generator(write, solve, review, bank, critic=critic,
                          per_level=settings.quiz_questions_per_level)
    try:
        # The writer of the CV features: what it writes is checked against the CV afterwards.
        writer = connect("groq", temperature=0.2, timeout=25, sleep=short_waits, complete_refused=True)
    except LlmNotReady:
        writer = None
    usage = Usage(engine)
    memory = MemoryStore()
    redis_url = settings.redis_url_value()
    store = memory if redis_url is None else ResilientStore(
        RedisStore(redis_url), memory, errors=RedisStore.ERRORS
    )
    return Services(
        finder=finder,
        embedder=embedder,
        match_model=MatchModel(folder) if folder.exists() else None,
        analyses=analyses,
        work=BoundedWork(settings.max_parallel_analyses, settings.reading_timeout_seconds),
        engine=engine,
        quizzes=quizzes,
        bank=bank,
        profiles=Profiles(engine),
        applications=Applications(engine),
        rewrites=Rewrites(engine),
        usage=usage,
        letters=Letters(engine),
        resumes=Resumes(engine),
        writer=writer,
        preparer=QuizPreparer(quizzes, analyses, finder, embedder, SkillCatalog.load(), generator,
                              rng=random.SystemRandom()),
        purger=Purger(analyses, settings.purge_interval_seconds, usage=usage),
        store=store,
        limiter=RateLimiter(store, rules_from(settings)),
    )
