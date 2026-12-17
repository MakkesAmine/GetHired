"""Deletes what has expired, by itself.

A row that has expired is no longer served (every read leaves it out), but it must not stay in the
database either: the promise is "erased after 24 hours", not "hidden after 24 hours". A pass runs at
the start and then every `interval_seconds`; one that fails is logged (its type, never its message)
and tried again at the next turn.
"""

import logging
import threading
from datetime import UTC, datetime

log = logging.getLogger("api")


class Purger:
    def __init__(self, analyses, interval_seconds: float = 3600, usage=None,
                 clock=lambda: datetime.now(UTC)):
        self.analyses, self.interval = analyses, interval_seconds
        self.usage, self.clock = usage, clock  # the old counts of the model's calls
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def purge_once(self) -> int:
        removed = self.analyses.purge_expired()
        if self.usage:
            removed += self.usage.purge(self.clock().date())
        if removed:
            log.info("purged %d expired rows", removed)
        return removed

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="purger", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.purge_once()
            except Exception as error:  # noqa: BLE001  the next turn tries again
                log.error("purge failed: %s", type(error).__name__)
            self._stop.wait(self.interval)
