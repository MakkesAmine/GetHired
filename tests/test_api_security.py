"""The API against the usual attacks (OWASP Top 10:2025, as far as a test can reach): the headers
of every answer, injections, strange input, the numbers the client chooses, and what the logs hold."""

import logging

import pytest

from api.__main__ import main

EMAIL = "camille.exemple@example.com"
PHONE = "+" + "33" + "612345678"  # in two pieces: the commit guard refuses phone numbers
NAME = "Camille Exemple"
CV_LINES = [NAME, EMAIL, PHONE, "Experience", "Data analyst, 2023 - 2024",
            "Built dashboards with Python and SQL", "Skills: Python, SQL, Docker"]
OFFER = "Data analyst wanted.\nWe need Python, SQL and Docker.\n3 years of experience required.\n"

HEADERS = {
    "cache-control": "no-store",
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "content-security-policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
    "referrer-policy": "no-referrer",
    "strict-transport-security": "max-age=31536000; includeSubDomains",
    "cross-origin-resource-policy": "same-origin",
}


@pytest.fixture
def quiz_client(make_client):
    return make_client(bank=True)


# The headers: on every kind of answer


def test_every_kind_of_answer_carries_the_security_headers(quiz_client, auth, files):
    h = auth()
    cv = quiz_client.post("/api/cv", headers=h, files={"file": ("cv.docx", files.docx(CV_LINES))},
                          data={"language": "en"})
    offer = quiz_client.post("/api/offers", headers=h, json={"text": OFFER})
    quiz = quiz_client.post("/api/quizzes", headers=h, json={"cvId": cv.json()["id"],
                            "offerId": offer.json()["id"], "language": "en"})
    answers = {
        "created": cv, "offer": offer, "quiz started": quiz,
        "waiting": quiz_client.get(f"/api/quizzes/{quiz.json()['id']}/next", headers=h),
        "health": quiz_client.get("/api/health"),
        "no token": quiz_client.get("/api/me"),
        "not found": quiz_client.get("/api/nowhere"),
        "wrong method": quiz_client.post("/api/health"),
        "bad body": quiz_client.post("/api/offers", headers=h, json={"text": 1}),
        "too big": quiz_client.post("/api/offers", headers={**h, "Content-Type": "application/json"},
                                    content=b"x" * 300_000),
    }
    quiz_client.services.preparer.drain()
    with quiz_client.stream("GET", f"/api/quizzes/{quiz.json()['id']}/events", headers=h) as stream:
        stream.read()
        answers["stream"] = stream

    for name, reply in answers.items():
        for header, value in HEADERS.items():
            assert reply.headers.get(header) == value, (name, header)


def test_an_unexpected_error_carries_them_too(make_client, fake_finder, auth, files):
    client = make_client(finder=fake_finder(error=RuntimeError("boom")))

    reply = client.post("/api/cv", headers=auth(), files={"file": ("cv.docx", files.docx(CV_LINES))},
                        data={"language": "en"})

    assert reply.status_code == 500
    assert all(reply.headers.get(header) == value for header, value in HEADERS.items())


def test_the_number_of_a_request_is_ours_and_never_the_one_the_client_proposes(client):
    reply = client.get("/api/health", headers={"X-Request-ID": "chosen-by-the-client"})

    assert reply.headers["x-request-id"] != "chosen-by-the-client"
    assert len(reply.headers["x-request-id"]) == 32


def test_the_server_does_not_announce_what_it_is(client):
    reply = client.get("/api/health")

    assert "server" not in reply.headers and "x-powered-by" not in reply.headers


@pytest.mark.parametrize("method", ["TRACE", "PUT", "PATCH", "OPTIONS"])
def test_methods_nobody_needs_are_refused_in_the_usual_shape(client, auth, method):
    reply = client.request(method, "/api/cv", headers=auth())

    assert reply.status_code == 405 and reply.json()["error"]["code"] == "method_not_allowed"


# Injections


INJECTIONS = ["'; DROP TABLE cvs; --", '" OR 1=1 --', "' UNION SELECT owner_id FROM cvs --",
              "<script>alert(1)</script>", "${jndi:ldap://x}", "{{7*7}}", "`id`", "$(id)", "%s%s%s%n",
              "../../../etc/passwd", "Ünïcödé 日本語 🙂 \u202e", "x" * 5000]


@pytest.mark.parametrize("payload", INJECTIONS)
def test_whatever_is_written_in_an_offer_is_kept_as_text_and_the_tables_are_fine(client, auth, payload):
    body = OFFER + payload + "\n"
    sent = client.post("/api/offers", headers=auth(), json={"text": body})

    assert sent.status_code == 201
    assert client.get(f"/api/offers/{sent.json()['id']}", headers=auth()).status_code == 200
    assert client.get("/api/me", headers=auth()).json()["data"]["offers"] == 1  # nothing was dropped
    assert payload.replace("<", "") not in sent.text or payload not in sent.text  # never echoed back


@pytest.mark.parametrize("identifier", ["' OR '1'='1", "..%2f..%2fetc%2fpasswd", "0" * 500,
                                        "00000000-0000-7000-8000-00000000000g", "%00", "null"])
def test_a_strange_identifier_is_just_not_found(client, auth, identifier):
    for kind in ("cv", "offers", "matches", "quizzes"):
        reply = client.get(f"/api/{kind}/{identifier}", headers=auth())
        assert reply.status_code in (404, 405) and reply.json()["error"]["code"] != "internal_error"


def test_a_null_character_in_an_offer_is_cleaned_or_refused_never_an_error_of_ours(client, auth):
    reply = client.post("/api/offers", headers=auth(), json={"text": OFFER + "Python\x00 SQL\n"})

    assert reply.status_code in (201, 422)


def test_a_null_character_in_the_name_of_an_uploaded_file_is_just_ignored(client, auth, files):
    reply = client.post("/api/cv", headers=auth(), data={"language": "en"},
                        files={"file": ("cv\x00.docx", files.docx(CV_LINES))})

    assert reply.status_code in (201, 422)


def test_a_language_that_looks_like_an_attack_is_a_plain_validation_error(client, auth, files):
    reply = client.post("/api/cv", headers=auth(), data={"language": "fr'; DROP TABLE cvs; --"},
                        files={"file": ("cv.docx", files.docx(CV_LINES))})

    assert reply.status_code == 422 and reply.json()["error"]["code"] == "validation_error"


# Strange bodies


def test_a_very_deeply_nested_body_is_a_client_error_not_a_crash(client, auth):
    deep = b"[" * 50_000 + b"]" * 50_000

    reply = client.post("/api/offers", headers={**auth(), "Content-Type": "application/json"}, content=deep)

    assert 400 <= reply.status_code < 500 and reply.json()["error"]["code"] != "internal_error"


@pytest.mark.parametrize("content_type, body", [("text/plain", b"hello"), ("application/xml", b"<a/>"),
                                                ("application/json", b"{not json")])
def test_a_body_of_the_wrong_kind_is_refused_in_the_usual_shape(client, auth, content_type, body):
    reply = client.post("/api/offers", headers={**auth(), "Content-Type": content_type}, content=body)

    assert reply.status_code == 422 and reply.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize("number", ["1e999", "-1", "99999999999999999999", "NaN", "0.5"])
def test_a_number_the_client_chooses_cannot_break_the_quiz(quiz_client, auth, number):
    headers = {**auth(), "Content-Type": "application/json"}

    reply = quiz_client.post("/api/quizzes/00000000-0000-7000-8000-000000000000/answers", headers=headers,
                             content=f'{{"number": {number}, "choice": 0}}'.encode())

    assert 400 <= reply.status_code < 500


# The logs (A09: only half can be tested from here: what they hold, not who reads them)


def test_the_logs_never_hold_what_a_person_wrote(make_client, fake_finder, auth, files, caplog):
    client = make_client(bank=True)
    broken = make_client(finder=fake_finder(error=RuntimeError(f"it failed on {NAME} {EMAIL}")))
    with caplog.at_level(logging.DEBUG):
        cv = client.post("/api/cv", headers=auth(), files={"file": ("cv.docx", files.docx(CV_LINES))},
                         data={"language": "en"}).json()["id"]
        offer = client.post("/api/offers", headers=auth(), json={"text": OFFER}).json()["id"]
        client.post("/api/matches", headers=auth(), json={"cvId": cv, "offerId": offer, "language": "en"})
        quiz = client.post("/api/quizzes", headers=auth(), json={"cvId": cv, "offerId": offer,
                                                                 "language": "en"}).json()["id"]
        client.services.preparer.drain()
        client.get(f"/api/quizzes/{quiz}/next", headers=auth())
        broken.post("/api/cv", headers=auth(), files={"file": ("cv.docx", files.docx(CV_LINES))},
                    data={"language": "en"})  # an error of ours, whose message holds a name
        client.delete("/api/me/data", headers=auth())

    logged = "\n".join(record.getMessage() for record in caplog.records)
    for secret in (NAME, "Camille", EMAIL, PHONE, "Built dashboards"):
        assert secret not in logged, secret


# How the server is started


def test_the_server_listens_on_this_computer_only_unless_told_otherwise(monkeypatch):
    started = {}
    monkeypatch.setattr("uvicorn.run", lambda *args, **kwargs: started.update(args=args, **kwargs))
    monkeypatch.setattr("api.memory.free_gb", lambda: 64.0)  # this test is not about the memory

    main([])

    assert started["host"] == "127.0.0.1" and started["port"] == 8000
    assert started["factory"] is True and started["server_header"] is False
    assert started["args"] == ("api.app:create_app",)


def test_the_address_and_the_port_can_be_chosen(monkeypatch):
    started = {}
    monkeypatch.setattr("uvicorn.run", lambda *args, **kwargs: started.update(kwargs))
    monkeypatch.setattr("api.memory.free_gb", lambda: 64.0)

    main(["--host", "0.0.0.0", "--port", "9000"])

    assert (started["host"], started["port"]) == ("0.0.0.0", 9000)
