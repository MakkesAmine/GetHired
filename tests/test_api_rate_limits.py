"""Limits of use, per owner and per address, and the cache of what an offer asks for. None of it
may stop the API when Redis is down."""

import pytest

from api.auth import Owner
from api.errors import ApiError
from api.limits import RateLimiter, Rule
from api.store import MemoryStore

OFFER = "Data analyst wanted.\nWe need Python, SQL and Docker.\n3 years of experience required.\n"
CV_LINES = ["Experience", "Data analyst, 2023 - 2024", "Skills: Python, SQL, Docker"]


class Seconds:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def limiter(rules, seconds=None):
    seconds = seconds or Seconds()
    return RateLimiter(MemoryStore(clock=seconds), rules), seconds


def refused(call):
    with pytest.raises(ApiError) as error:
        call()
    return error.value


# The rules


def test_an_owner_may_do_a_thing_up_to_its_limit_and_no_more():
    guard, _ = limiter({"cv": Rule(per_owner=2, per_address=10)})
    me = Owner("me", "user")

    guard.check("cv", me)
    guard.check("cv", me)
    error = refused(lambda: guard.check("cv", me))

    assert (error.status, error.code) == (429, "rate_limited")
    assert error.details == {"scope": "owner", "limit": 2}
    assert int(error.headers["Retry-After"]) > 0


def test_another_owner_is_not_affected():
    guard, _ = limiter({"cv": Rule(per_owner=1, per_address=10)})
    guard.check("cv", Owner("me", "user"))

    guard.check("cv", Owner("someone", "user"))  # no error


def test_owners_who_come_from_the_same_address_share_the_limit_of_the_address():
    guard, _ = limiter({"cv": Rule(per_owner=5, per_address=3)})

    for number in range(3):  # three different guests, one address
        guard.check("cv", Owner(f"guest-{number}", "guest", ip="203.0.113.7"))
    error = refused(lambda: guard.check("cv", Owner("guest-3", "guest", ip="203.0.113.7")))

    assert error.details == {"scope": "address", "limit": 3}
    guard.check("cv", Owner("guest-4", "guest", ip="198.51.100.2"))  # another address: fine


def test_without_an_address_only_the_owner_is_limited():
    guard, _ = limiter({"cv": Rule(per_owner=3, per_address=1)})

    for _ in range(3):
        guard.check("cv", Owner("me", "user"))  # no address: the limit of the address is not used


def test_things_with_different_names_are_counted_apart():
    guard, _ = limiter({"cv": Rule(1, 10), "offers": Rule(1, 10)})
    me = Owner("me", "user")
    guard.check("cv", me)

    guard.check("offers", me)


def test_when_the_hour_is_over_the_owner_may_start_again():
    guard, seconds = limiter({"cv": Rule(per_owner=1, per_address=10)})
    me = Owner("me", "user")
    guard.check("cv", me)
    refused(lambda: guard.check("cv", me))
    seconds.now += 3601

    guard.check("cv", me)


def test_the_time_to_wait_is_the_time_left_in_the_hour():
    guard, seconds = limiter({"cv": Rule(per_owner=1, per_address=10)})
    me = Owner("me", "user")
    guard.check("cv", me)
    seconds.now += 600

    assert int(refused(lambda: guard.check("cv", me)).headers["Retry-After"]) == 3000


# In the API


def upload(client, files, auth, owner="owner-1", ip=None, kind="user"):
    return client.post("/api/cv", headers=auth(owner, kind, ip),
                       files={"file": ("cv.docx", files.docx(CV_LINES))}, data={"language": "en"})


@pytest.fixture
def small(make_client):
    return make_client(limit_cv=2, limit_offers=1, limit_matches=1, limit_quizzes=1, limit_address_factor=2)


def test_the_third_cv_of_an_hour_is_refused_with_the_time_to_wait(small, files, auth):
    statuses = [upload(small, files, auth).status_code for _ in range(2)]

    reply = upload(small, files, auth)

    assert statuses == [201, 201] and reply.status_code == 429
    assert reply.json()["error"]["code"] == "rate_limited"
    assert reply.json()["error"]["details"] == {"scope": "owner", "limit": 2}
    assert int(reply.headers["retry-after"]) > 0


def test_a_refused_upload_leaves_nothing_behind(small, files, auth):
    for _ in range(3):
        upload(small, files, auth)

    assert small.get("/api/me", headers=auth()).json()["data"]["cvs"] == 2


def test_each_owner_has_their_own_limit(small, files, auth):
    for _ in range(3):
        upload(small, files, auth)

    assert upload(small, files, auth, owner="owner-2").status_code == 201


def test_guests_who_come_from_one_address_share_its_limit(small, files, auth):
    codes = [upload(small, files, auth, owner=f"guest-{n}", ip="203.0.113.7", kind="guest").status_code
             for n in range(5)]

    assert codes == [201, 201, 201, 201, 429]  # the address may do twice the limit of one owner
    other = upload(small, files, auth, owner="guest-9", ip="198.51.100.2", kind="guest")
    assert other.status_code == 201


def test_offers_matches_and_quizzes_have_their_own_limits(small, files, auth):
    cv = upload(small, files, auth).json()["id"]
    first = small.post("/api/offers", headers=auth(), json={"text": OFFER})
    second = small.post("/api/offers", headers=auth(), json={"text": OFFER})
    body = {"cvId": cv, "offerId": first.json()["id"], "language": "en"}
    matches = [small.post("/api/matches", headers=auth(), json=body).status_code for _ in range(2)]
    quizzes = [small.post("/api/quizzes", headers=auth(), json=body).status_code for _ in range(2)]

    assert (first.status_code, second.status_code) == (201, 429)
    assert matches == [201, 429] and quizzes == [201, 429]  # the second quiz is the 429, not a 200


def test_reading_is_never_limited(small, files, auth):
    cv = upload(small, files, auth).json()["id"]

    codes = {small.get(f"/api/cv/{cv}", headers=auth()).status_code for _ in range(15)}
    codes |= {small.get("/api/me", headers=auth()).status_code for _ in range(15)}
    codes |= {small.get("/api/health").status_code for _ in range(15)}

    assert codes == {200}


def test_the_limits_have_sensible_defaults(client, files, auth):
    assert [upload(client, files, auth).status_code for _ in range(10)] == [201] * 10
    assert upload(client, files, auth).status_code == 429  # ten CVs an hour


def test_the_health_check_says_where_the_counters_are_kept(client):
    assert client.get("/api/health").json() == {"status": "ok", "database": True, "cache": "memory"}


def test_when_redis_is_gone_the_api_goes_on_and_still_limits(make_client, files, auth):
    broken = make_client(redis_url="redis://127.0.0.1:1/0", limit_cv=2)

    codes = [upload(broken, files, auth).status_code for _ in range(3)]

    assert codes == [201, 201, 429]
    assert broken.get("/api/health").json()["cache"] == "memory"


# The cache of what an offer asks for


def test_what_an_offer_asks_for_is_worked_out_once(make_client, fake_finder, auth):
    finder = fake_finder()
    client = make_client(finder=finder)
    sent = client.post("/api/offers", headers=auth(), json={"text": OFFER}).json()
    calls = finder.calls

    again = [client.get(f"/api/offers/{sent['id']}", headers=auth()).json() for _ in range(3)]

    assert finder.calls == calls and again == [sent] * 3


def test_the_same_offer_pasted_by_someone_else_is_not_worked_out_again(make_client, fake_finder, auth):
    finder = fake_finder()
    client = make_client(finder=finder)
    first = client.post("/api/offers", headers=auth(), json={"text": OFFER}).json()
    calls = finder.calls

    second = client.post("/api/offers", headers=auth("owner-2"), json={"text": OFFER}).json()

    assert finder.calls == calls and second["id"] != first["id"]
    assert {k: v for k, v in second.items() if k not in ("id", "createdAt", "expiresAt")} == {
        k: v for k, v in first.items() if k not in ("id", "createdAt", "expiresAt")}


def test_a_cv_is_never_cached_or_shared(make_client, fake_finder, files, auth):
    finder = fake_finder()
    client = make_client(finder=finder)
    upload(client, files, auth, owner="owner-1")
    calls = finder.calls

    upload(client, files, auth, owner="owner-2")  # the very same file, another person

    assert finder.calls > calls
