"""A sweep of every address the API declares, so that a new one cannot forget who may use it.

Each object of one account is made once; then every address with an identifier is asked by another
account (it must find nothing), and every address is asked without a token and by a guest.
"""

import json

import pytest

from core.letter import SCHEMA as LETTER_SCHEMA
from tests.conftest import CV_LINES, Files

# What someone without an account may do: send a CV and an offer, compare them, and erase.
GUEST_MAY = {
    ("get", "/api/me"), ("delete", "/api/me/data"), ("delete", "/api/me/all"), ("post", "/api/cv"),
    ("get", "/api/cv/{cv_id}"), ("post", "/api/offers"), ("get", "/api/offers/{offer_id}"),
    ("post", "/api/matches"), ("get", "/api/matches/{match_id}"),
}
OPEN = {("get", "/api/health")}  # no token at all
# A guest has no quiz (creating one needs an account): reading one finds nothing.
GUEST_FINDS_NOTHING = {("get", f"/api/quizzes/{{quiz_id}}{end}") for end in ("", "/next", "/result", "/events")} | {
    ("post", "/api/quizzes/{quiz_id}/answers"), ("post", "/api/quizzes/{quiz_id}/items/{number}/report")}
SERVER_ONLY = {("post", "/api/me/adopt")}  # its own token, tested in test_api_adopt.py

OFFER = "Data analyst wanted. We need Python, SQL and Docker. Three years of experience."
RESUME = {"name": "CV", "language": "en", "country": "fr", "data": {"headline": "Analyst"}}
BODIES = {
    ("patch", "/api/applications/{application_id}"): {"notes": "not yours"},
    ("patch", "/api/rewrites/{rewrite_id}/lines/{index}"): {"choice": "rejected"},
    ("patch", "/api/letters/{letter_id}"): {"body": "not yours"},
    ("put", "/api/resumes/{resume_id}"): {**RESUME, "version": 1},
    ("post", "/api/quizzes/{quiz_id}/answers"): {"number": 1, "choice": 0},
}


class Writer:
    model = "fake/writer"

    def __call__(self, prompt, schema=None):
        if schema == LETTER_SCHEMA:
            return json.dumps({"paragraphs": [{"sentences": [{"text": "Your offer interests me.", "lines": []}]}]})
        return json.dumps({"rewrites": [{"id": 1, "text": "Reported sales for the whole team"}]})


def addresses(app):
    return [(method, path) for path, methods in app.openapi()["paths"].items() for method in methods]


@pytest.fixture
def world(make_client, auth, upload):
    """A client, and the identifier of one object of each kind, all of owner-1."""
    client = make_client(writer=Writer(), bank=True)
    h = auth("owner-1")
    weak = [*CV_LINES[:6], "- monthly sales reports for the whole team", *CV_LINES[6:]]
    cv = upload(Files.docx(weak), the_client=client).json()["id"]
    offer = client.post("/api/offers", headers=h, json={"text": OFFER}).json()["id"]
    match = client.post("/api/matches", headers=h, json={"cvId": cv, "offerId": offer}).json()["id"]
    quiz = client.post("/api/quizzes", headers=h, json={"cvId": cv, "offerId": offer}).json()["id"]
    client.services.preparer.drain()
    application = client.post("/api/applications", headers=h, json={"company": "A", "title": "B"}).json()["id"]
    rewrite = client.post(f"/api/cv/{cv}/rewrites", headers=h).json()["id"]
    letter = client.post("/api/letters", headers=h, json={"cvId": cv, "offerId": offer, "company": "A",
                                                          "title": "B", "language": "en"}).json()["id"]
    resume = client.post("/api/resumes", headers=h, json=RESUME).json()["id"]
    values = {"cv_id": cv, "offer_id": offer, "match_id": match, "quiz_id": quiz, "application_id": application,
              "rewrite_id": rewrite, "letter_id": letter, "resume_id": resume, "index": 0, "number": 1}
    return client, values


def test_every_address_with_an_identifier_finds_nothing_of_another_account(world, auth):
    client, values = world

    for method, path in addresses(client.app):
        if "{" not in path:
            continue
        address = path.format(**values)  # a new identifier in a path makes this fail: add it above
        reply = client.request(method.upper(), address, headers=auth("owner-2"), json=BODIES.get((method, path)))

        assert reply.status_code == 404, (method, path, reply.status_code, reply.text[:200])

    assert client.get(f"/api/letters/{values['letter_id']}", headers=auth()).status_code == 200
    assert client.get(f"/api/resumes/{values['resume_id']}", headers=auth()).status_code == 200


def test_every_address_but_health_needs_a_token(world):
    client, values = world

    for method, path in addresses(client.app):
        if (method, path) in OPEN:
            continue
        reply = client.request(method.upper(), path.format(**values))

        assert reply.status_code == 401, (method, path, reply.status_code)


def test_a_guest_reaches_only_what_needs_no_account(world, auth):
    client, values = world

    for method, path in addresses(client.app):
        if (method, path) in OPEN | GUEST_MAY | SERVER_ONLY:
            continue
        reply = client.request(method.upper(), path.format(**values), headers=auth("visitor", "guest"),
                               json=BODIES.get((method, path)))

        if (method, path) in GUEST_FINDS_NOTHING:
            assert reply.status_code == 404, (method, path, reply.status_code)
        else:
            assert (reply.status_code, reply.json()["error"]["code"]) == (403, "account_required"), (method, path)
