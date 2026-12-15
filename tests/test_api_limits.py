"""The size of a request is limited before the body is read, and while it is read."""

import asyncio

from api.middleware import BodyLimit


def run(limited, scope, receive):
    sent = []

    async def send(message):
        sent.append(message)

    asyncio.run(limited(scope, receive, send))
    return sent


def scope(path="/up", length=None):
    headers = [] if length is None else [(b"content-length", str(length).encode())]
    return {"type": "http", "path": path, "headers": headers}


async def drain(scope_, receive, send):
    while (await receive()).get("more_body"):
        pass
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b""})


def test_a_declared_size_over_the_limit_is_refused_without_reading_a_byte():
    reached = []

    async def app(scope_, receive, send):
        reached.append(True)

    async def receive():
        raise AssertionError("the body must not be read")

    sent = run(BodyLimit(app, {"/up": 100}, default=100), scope(length=101), receive)

    assert sent[0]["status"] == 413 and reached == []


def test_a_body_that_lies_about_its_size_is_stopped_when_it_goes_over():
    chunks = iter([{"type": "http.request", "body": b"x" * 60, "more_body": True},
                   {"type": "http.request", "body": b"x" * 60, "more_body": False}])

    async def receive():
        return next(chunks)

    sent = run(BodyLimit(drain, {"/up": 100}, default=100), scope(length=10), receive)

    assert sent[0]["status"] == 413


def test_a_body_with_no_declared_size_is_counted_too():
    chunks = iter([{"type": "http.request", "body": b"x" * 150, "more_body": False}])

    async def receive():
        return next(chunks)

    assert run(BodyLimit(drain, {"/up": 100}, default=100), scope(), receive)[0]["status"] == 413


def test_a_body_within_the_limit_goes_through():
    chunks = iter([{"type": "http.request", "body": b"x" * 100, "more_body": False}])

    async def receive():
        return next(chunks)

    assert run(BodyLimit(drain, {"/up": 100}, default=100), scope(length=100), receive)[0]["status"] == 200


def test_each_address_has_its_own_limit_and_the_others_have_the_default():
    chunks = iter([{"type": "http.request", "body": b"x" * 150, "more_body": False}])

    async def receive():
        return next(chunks)

    limited = BodyLimit(drain, {"/up": 1000}, default=100)

    assert run(limited, scope("/up"), receive)[0]["status"] == 200
    assert run(limited, scope("/other", length=150), receive)[0]["status"] == 413
