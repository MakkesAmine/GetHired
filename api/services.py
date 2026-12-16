"""What the routes work with: the models, the database, and a limit on heavy work.

Reading a file and finding its skills take seconds of computer and a lot of memory. `BoundedWork`
lets a few jobs run at once, gives each a time to finish, and answers "busy" to the rest rather
than queueing without end. A job that is given up is not stopped (a thread cannot be), but it
keeps its place until it ends, so abandoned jobs can never pile up beyond the limit.
"""

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.engine import Engine

from api.db.analyses import Analyses
from api.db.bank import PostgresQuestionBank
from api.db.quizzes import Quizzes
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

    def run(self, job, *arguments):
        if not self._places.acquire(timeout=self.wait_for_a_place):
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
    preparer: QuizPreparer
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    poll_seconds: float = 1.0  # how often the live progress of a quiz looks at the database
    stream_limit_seconds: float = 900.0  # a live progress that has gone on this long is closed
    purger: Purger | None = None
    store: Store = field(default_factory=MemoryStore)  # counters and cached answers
    limiter: RateLimiter | None = None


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
        preparer=QuizPreparer(quizzes, analyses, finder, embedder, SkillCatalog.load(), generator,
                              rng=random.SystemRandom()),
        purger=Purger(analyses, settings.purge_interval_seconds),
        store=store,
        limiter=RateLimiter(store, rules_from(settings)),
    )
