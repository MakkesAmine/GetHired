"""What the routes work with: the models, the database, and a limit on heavy work.

Reading a file and finding its skills take seconds of computer and a lot of memory. `BoundedWork`
lets a few jobs run at once, gives each a time to finish, and answers "busy" to the rest rather
than queueing without end. A job that is given up is not stopped (a thread cannot be), but it
keeps its place until it ends, so abandoned jobs can never pile up beyond the limit.
"""

import threading
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from typing import Any

from sqlalchemy.engine import Engine

from api.db.analyses import Analyses
from api.errors import ApiError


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


def load_services(settings) -> Services:
    """The real models and database. Slow (the models weigh about 3 GB): done once, at start."""
    from sqlalchemy import create_engine

    from core.match_model import MatchModel
    from core.models import MODELS, load_finder

    finder, embedder = load_finder()
    folder = MODELS / "matching"
    engine = create_engine(settings.database_url.get_secret_value(), pool_pre_ping=True)
    return Services(
        finder=finder,
        embedder=embedder,
        match_model=MatchModel(folder) if folder.exists() else None,
        analyses=Analyses(engine),
        work=BoundedWork(settings.max_parallel_analyses, settings.reading_timeout_seconds),
        engine=engine,
    )
