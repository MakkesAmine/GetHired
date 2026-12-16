"""Prepares a quiz in the background, one question at a time.

One worker per server, one quiz at a time: the models are limited (per minute and per day), so
more workers would only wait on each other. Each question is saved as soon as it is ready, which
is what lets the first one be shown while the others are still being written.

The work can be repeated without harm: a question that is already in the quiz is not made again.
So a server that stops in the middle of a quiz simply goes on at the next start.
"""

import logging
import random
import threading
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime

from api.db.analyses import Analyses
from api.db.quizzes import Quizzes
from core.llm import LlmQuota
from core.matching import read_cv
from core.offer import read_offer
from core.quiz.skills import SkillCatalog, choose_skills

log = logging.getLogger("api")
LEVELS = (1, 2, 3)  # basic notions, practical use, advanced: one question each, as in the terminal


class Busy(RuntimeError):
    """Too many quizzes are waiting to be prepared."""


class QuizPreparer:
    MAX_WAITING = 20

    def __init__(
        self,
        quizzes: Quizzes,
        analyses: Analyses,
        finder,
        embedder,
        catalog: SkillCatalog,
        generator,
        rng: random.Random | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self.quizzes, self.analyses, self.finder, self.embedder = quizzes, analyses, finder, embedder
        self.catalog, self.generator = catalog, generator
        self.rng, self.clock = rng or random.SystemRandom(), clock
        self._waiting: deque = deque()
        self._lock, self._wake = threading.Lock(), threading.Event()
        self._thread: threading.Thread | None = None
        self._stopping = False

    # The queue

    @property
    def waiting(self) -> int:
        with self._lock:
            return len(self._waiting)

    def submit(self, quiz_id) -> None:
        with self._lock:
            if len(self._waiting) >= self.MAX_WAITING:
                raise Busy("too many quizzes are waiting")
            self._waiting.append(quiz_id)
        self._wake.set()

    def resume(self) -> None:
        """After a start: the quizzes that were being prepared when the server stopped."""
        for quiz_id in self.quizzes.preparing():
            self.submit(quiz_id)

    def _next(self):
        with self._lock:
            return self._waiting.popleft() if self._waiting else None

    def drain(self) -> None:
        """Prepares everything that is waiting, here and now (for tests and scripts)."""
        while (quiz_id := self._next()) is not None:
            self._safely(quiz_id)

    def start(self) -> None:
        self._stopping = False
        self._thread = threading.Thread(target=self._loop, name="quiz-preparer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopping = True
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=10)

    def _loop(self) -> None:
        while not self._stopping:
            quiz_id = self._next()
            if quiz_id is None:
                self._wake.wait(timeout=1.0)
                self._wake.clear()
                continue
            self._safely(quiz_id)

    def _safely(self, quiz_id) -> None:
        try:
            self.prepare(quiz_id)
        except Exception as error:  # noqa: BLE001  one quiz must not stop the worker
            log.error("quiz preparation failed: %s (quiz %s)", type(error).__name__, quiz_id)
            try:
                self._settle(quiz_id, quota=False)
            except Exception as again:  # noqa: BLE001  the quiz stays as it is: it can be resumed
                log.error("quiz left as it was: %s (quiz %s)", type(again).__name__, quiz_id)

    # The preparation

    def prepare(self, quiz_id) -> None:
        quiz = self.quizzes.get_any(quiz_id)
        if quiz is None or quiz.status != "preparing":
            return
        if not quiz.skill_keys:
            if not self._plan(quiz):
                return
            quiz = self.quizzes.get_any(quiz_id)
        present = {(item.skill_key, item.level) for item in self.quizzes.items(quiz_id)}
        quota = False
        for key, title in zip(quiz.skill_keys, quiz.skill_titles):
            details = self.catalog.details(key)
            for level in LEVELS:
                if (key, level) in present or details is None:
                    continue
                try:
                    made = self.generator(details, quiz.language, level)
                except LlmQuota:
                    quota = True  # said once at the end; the other questions go on
                    continue
                except Exception as error:  # noqa: BLE001  a question lost, not the quiz
                    log.error("question not made: %s (quiz %s)", type(error).__name__, quiz_id)
                    continue
                if made.question is not None:
                    shuffle = self.rng.sample(range(4), 4)
                    self.quizzes.add_item(quiz_id, skill_title=title, question=made.question, shuffle=shuffle)
        self._settle(quiz_id, quota)

    def _plan(self, quiz) -> bool:
        """Chooses the skills the ad asks and the CV shows. False (and a failed quiz) if none."""
        cv = self.analyses.get_cv(quiz.owner_id, quiz.cv_id)
        offer = self.analyses.get_offer(quiz.owner_id, quiz.offer_id)
        if cv is None or offer is None:  # expired while it waited
            self.quizzes.finish_preparation(quiz.id, status="failed", failure="nothing_prepared")
            return False
        skills = choose_skills(
            read_cv(cv.text, self.finder, self.embedder.passages),
            read_offer(offer.text, self.finder, self.embedder.queries),
            self.catalog,
        )
        if not skills:
            self.quizzes.finish_preparation(quiz.id, status="failed", failure="no_skill")
            return False
        french = quiz.language == "fr"
        self.quizzes.plan(quiz.id, [(s.key, s.title_fr if french else s.title) for s in skills])
        return True

    def _settle(self, quiz_id, quota: bool) -> None:
        """What is ready is ready: the quiz is served with the questions that could be made."""
        items = self.quizzes.items(quiz_id)
        if not items:
            self.quizzes.finish_preparation(
                quiz_id, status="failed", failure="nothing_prepared", quota_reached=quota
            )
            return
        self.quizzes.finish_preparation(quiz_id, status="ready", quota_reached=quota)
        if all(item.answered_at is not None for item in items):  # answered while it was prepared
            self.quizzes.mark_finished(quiz_id, self.clock())
