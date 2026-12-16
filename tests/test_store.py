"""The small shared memory of the API (counters and cached answers): in the process, in Redis, or
in Redis with the process as a safety net. A Redis that goes down must never stop the API."""

import threading

import pytest

from api.store import MemoryStore, RedisStore, ResilientStore


class Seconds:
    """A clock in seconds that a test can move."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def seconds():
    return Seconds()


# In the process


def test_a_counter_counts_the_hits_of_its_window(seconds):
    store = MemoryStore(clock=seconds)

    counts = [store.hit("a", 60)[0] for _ in range(3)]

    assert counts == [1, 2, 3]


def test_a_counter_says_how_long_until_its_window_ends(seconds):
    store = MemoryStore(clock=seconds)
    store.hit("a", 60)
    seconds.now += 25.2

    assert store.hit("a", 60) == (2, 35)  # rounded up: 34.8 seconds left


def test_a_new_window_starts_from_zero(seconds):
    store = MemoryStore(clock=seconds)
    store.hit("a", 60)
    store.hit("a", 60)
    seconds.now += 61

    assert store.hit("a", 60)[0] == 1


def test_counters_with_different_keys_do_not_mix(seconds):
    store = MemoryStore(clock=seconds)
    store.hit("a", 60)
    store.hit("a", 60)

    assert store.hit("b", 60)[0] == 1


def test_a_value_is_kept_for_its_time_only(seconds):
    store = MemoryStore(clock=seconds)
    store.put("k", "v", 10)

    seen = [store.get("k")]
    seconds.now += 11
    seen.append(store.get("k"))

    assert seen == ["v", None] and store.get("never-there") is None


def test_putting_again_replaces_the_value_and_restarts_the_time(seconds):
    store = MemoryStore(clock=seconds)
    store.put("k", "old", 10)
    seconds.now += 8
    store.put("k", "new", 10)
    seconds.now += 8

    assert store.get("k") == "new"


def test_it_does_not_grow_without_end(seconds):
    store = MemoryStore(clock=seconds, max_keys=100)
    for number in range(150):
        store.put(f"k{number}", "v", 1000)
        seconds.now += 0.001

    assert len(store.keys()) <= 100 and store.get("k149") == "v"  # the newest stay


def test_expired_keys_go_first_when_it_is_full(seconds):
    store = MemoryStore(clock=seconds, max_keys=10)
    for number in range(10):
        store.put(f"old{number}", "v", 5)
    seconds.now += 10
    store.put("fresh", "v", 1000)

    assert store.keys() == ["fresh"]


def test_it_is_a_memory_store(seconds):
    assert MemoryStore(clock=seconds).kind == "memory"


def test_many_threads_count_exactly(seconds):
    store = MemoryStore(clock=seconds)

    def hit():
        for _ in range(100):
            store.hit("a", 60)

    threads = [threading.Thread(target=hit) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert store.hit("a", 60)[0] == 801


# Redis with the process as a safety net


class Broken:
    """A store whose server is gone."""

    kind = "redis"

    def __init__(self):
        self.calls = 0

    def hit(self, key, window_seconds):
        self.calls += 1
        raise ConnectionError("the server is gone")

    get = put = hit


def resilient(primary, seconds, retry=30):
    return ResilientStore(primary, MemoryStore(clock=seconds), errors=(ConnectionError,),
                          retry_seconds=retry, clock=seconds)


def test_when_the_server_is_gone_the_process_takes_over(seconds):
    store = resilient(Broken(), seconds)

    counts = [store.hit("a", 60)[0] for _ in range(3)]
    store.put("k", "v", 60)

    assert counts == [1, 2, 3] and store.get("k") == "v" and store.kind == "memory"


def test_a_server_that_is_gone_is_not_asked_again_at_every_call(seconds):
    primary = Broken()
    store = resilient(primary, seconds)

    for _ in range(10):
        store.hit("a", 60)

    assert primary.calls == 1


def test_the_server_is_tried_again_after_a_while_and_used_when_it_is_back(seconds, caplog):
    class Back(Broken):
        def __init__(self):
            super().__init__()
            self.up = False
            self.memory = {}

        def hit(self, key, window_seconds):
            if not self.up:
                return super().hit(key, window_seconds)
            self.memory[key] = self.memory.get(key, 0) + 1
            return self.memory[key], window_seconds

    primary = Back()
    store = resilient(primary, seconds, retry=30)
    store.hit("a", 60)
    primary.up = True
    seconds.now += 31

    assert store.hit("a", 60) == (1, 60) and store.kind == "redis"


def test_the_failure_is_logged_once_by_its_type_and_never_by_its_message(seconds, caplog):
    store = resilient(Broken(), seconds)

    with caplog.at_level("WARNING", logger="api"):
        store.hit("a", 60)
        store.hit("a", 60)

    logged = [record.getMessage() for record in caplog.records]
    assert len(logged) == 1 and "ConnectionError" in logged[0] and "gone" not in logged[0]


class Silent(Broken):
    """A server that was never asked yet: the check is the first to find out that it is gone."""

    def ping(self):
        self.calls += 1
        raise ConnectionError("gone")


def test_the_check_says_where_the_counters_are_really_kept(seconds):
    assert MemoryStore(clock=seconds).check() == "memory"
    assert resilient(Silent(), seconds).check() == "memory"  # not "redis" just because it is configured


def test_a_check_that_finds_the_server_gone_leaves_it_alone_for_a_while(seconds):
    primary = Silent()
    store = resilient(primary, seconds)

    store.check()
    store.check()
    store.hit("a", 60)

    assert primary.calls == 1 and store.kind == "memory"


def test_a_check_says_redis_when_the_server_answers(seconds):
    class Alive(Broken):
        def ping(self):
            return True

    assert resilient(Alive(), seconds).check() == "redis"


def test_an_error_of_another_kind_is_not_hidden(seconds):
    class Odd(Broken):
        def hit(self, key, window_seconds):
            raise ZeroDivisionError

    with pytest.raises(ZeroDivisionError):
        resilient(Odd(), seconds).hit("a", 60)


# A real Redis (skipped when there is none: docker compose --profile cache up -d --wait)


@pytest.fixture
def redis_store(redis_url):
    store = RedisStore(redis_url)
    store.client.flushdb()
    yield store
    store.client.flushdb()


def test_redis_counts_and_always_gives_the_counter_an_end(redis_store):
    counts = [redis_store.hit("a", 60) for _ in range(3)]

    assert [count for count, _ in counts] == [1, 2, 3]
    assert 0 < counts[-1][1] <= 60 and 0 < redis_store.client.ttl("gethired:a") <= 60


def test_redis_keeps_a_value_with_its_time(redis_store):
    redis_store.put("k", "v", 30)

    assert redis_store.get("k") == "v" and redis_store.get("nothing") is None
    assert 0 < redis_store.client.ttl("gethired:k") <= 30


def test_redis_counts_exactly_when_many_threads_hit_it(redis_store):
    def hit():
        for _ in range(25):
            redis_store.hit("a", 60)

    threads = [threading.Thread(target=hit) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert redis_store.hit("a", 60)[0] == 201


def test_a_redis_that_does_not_answer_is_an_error_the_safety_net_catches(seconds):
    unreachable = RedisStore("redis://127.0.0.1:1/0", timeout=0.2)
    store = ResilientStore(unreachable, MemoryStore(clock=seconds), errors=RedisStore.ERRORS,
                           retry_seconds=30, clock=seconds)

    assert store.hit("a", 60)[0] == 1 and store.kind == "memory"


def test_the_check_of_a_real_redis_pings_it(redis_store):
    assert redis_store.check() == "redis"
