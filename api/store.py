"""A small shared memory for the API: counters that limit use, and answers worth keeping a while.

Three flavours with the same three operations (`hit`, `get`, `put`):
- `MemoryStore`, in the process: always there, forgotten at a restart, not shared between servers;
- `RedisStore`, in Redis: shared and kept, when there is a Redis;
- `ResilientStore`: Redis, with the process as a safety net. When Redis does not answer, the API
  goes on with the memory of the process and tries Redis again after a while: a cache that is down
  must slow nothing down and stop nothing.

Nothing personal is kept here: counters are named after an owner or an address and expire with
their window, and cached answers are about the text of an offer, which belongs to nobody.
"""

import logging
import threading
import time
from collections.abc import Callable
from typing import Protocol

log = logging.getLogger("api")


class Store(Protocol):
    kind: str  # "memory" or "redis": where the counters are really kept right now

    def hit(self, key: str, window_seconds: int) -> tuple[int, int]:
        """One more hit for this key in its current window: (hits so far, seconds left)."""

    def get(self, key: str) -> str | None: ...

    def put(self, key: str, value: str, ttl_seconds: int) -> None: ...

    def check(self) -> str:
        """Asks now, and says where the counters are kept: "memory" or "redis"."""


class MemoryStore:
    kind = "memory"

    def __init__(self, clock: Callable[[], float] = time.time, max_keys: int = 50_000):
        self.clock, self.max_keys = clock, max_keys
        self._lock = threading.Lock()
        self._entries: dict[str, tuple[object, float]] = {}  # key -> (value, expires_at)

    def keys(self) -> list[str]:
        with self._lock:
            return list(self._entries)

    def _live(self, key: str):
        entry = self._entries.get(key)
        if entry is None or entry[1] <= self.clock():
            self._entries.pop(key, None)
            return None
        return entry

    def _make_room(self) -> None:
        if len(self._entries) < self.max_keys:
            return
        now = self.clock()
        for key in [key for key, (_, expires) in self._entries.items() if expires <= now]:
            del self._entries[key]
        if len(self._entries) >= self.max_keys:  # still full: the ones that end first go first
            ordered = sorted(self._entries, key=lambda key: self._entries[key][1])
            for key in ordered[: len(ordered) // 10 + 1]:
                del self._entries[key]

    def hit(self, key: str, window_seconds: int) -> tuple[int, int]:
        with self._lock:
            entry = self._live(key)
            if entry is None:
                self._make_room()
                entry = (0, self.clock() + window_seconds)
            count = entry[0] + 1
            self._entries[key] = (count, entry[1])
            return count, max(1, int(entry[1] - self.clock() + 0.999))

    def get(self, key: str) -> str | None:
        with self._lock:
            entry = self._live(key)
            return None if entry is None else entry[0]

    def put(self, key: str, value: str, ttl_seconds: int) -> None:
        with self._lock:
            self._make_room()
            self._entries[key] = (value, self.clock() + ttl_seconds)

    def check(self) -> str:
        return self.kind


class RedisStore:
    kind = "redis"
    PREFIX = "gethired:"
    ERRORS: tuple[type[BaseException], ...] = ()  # filled below, once the library is imported

    def __init__(self, url: str, timeout: float = 0.3):
        import redis

        self.client = redis.Redis.from_url(
            url, socket_timeout=timeout, socket_connect_timeout=timeout, decode_responses=True
        )

    def hit(self, key: str, window_seconds: int) -> tuple[int, int]:
        name = self.PREFIX + key
        pipe = self.client.pipeline(transaction=True)  # one step: no counter is ever left without an end
        pipe.set(name, 0, ex=window_seconds, nx=True)
        pipe.incr(name)
        pipe.ttl(name)
        _, count, left = pipe.execute()
        return int(count), max(1, int(left))

    def get(self, key: str) -> str | None:
        return self.client.get(self.PREFIX + key)

    def put(self, key: str, value: str, ttl_seconds: int) -> None:
        self.client.set(self.PREFIX + key, value, ex=ttl_seconds)

    def ping(self) -> None:
        self.client.ping()

    def check(self) -> str:
        self.ping()
        return self.kind


try:  # the errors of a Redis that is gone: no answer, a refused connection, a timeout
    import redis as _redis

    RedisStore.ERRORS = (_redis.RedisError, OSError)
except ImportError:  # pragma: no cover
    RedisStore.ERRORS = (OSError,)


class ResilientStore:
    def __init__(self, primary, fallback: MemoryStore, errors, retry_seconds: float = 30,
                 clock: Callable[[], float] = time.time):
        self.primary, self.fallback, self.errors = primary, fallback, errors
        self.retry_seconds, self.clock = retry_seconds, clock
        self._down_until = 0.0

    @property
    def kind(self) -> str:
        return self.fallback.kind if self.clock() < self._down_until else self.primary.kind

    def check(self) -> str:
        """Without this, `kind` says "redis" until an operation has failed, even if nobody is there."""
        if self.clock() >= self._down_until:
            try:
                self.primary.ping()
            except self.errors as error:
                self._lose(error)
        return self.kind

    def _lose(self, error: BaseException) -> None:
        self._down_until = self.clock() + self.retry_seconds
        log.warning("the cache does not answer (%s): the memory of the process takes over",
                    type(error).__name__)

    def _use(self, operation: str, *arguments):
        if self.clock() >= self._down_until:
            try:
                return getattr(self.primary, operation)(*arguments)
            except self.errors as error:
                self._lose(error)
        return getattr(self.fallback, operation)(*arguments)

    def hit(self, key: str, window_seconds: int) -> tuple[int, int]:
        return self._use("hit", key, window_seconds)

    def get(self, key: str) -> str | None:
        return self._use("get", key)

    def put(self, key: str, value: str, ttl_seconds: int) -> None:
        self._use("put", key, value, ttl_seconds)
