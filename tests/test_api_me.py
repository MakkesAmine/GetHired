"""Who am I, what is kept for me and until when; and nobody ever reaches the data of another."""

from datetime import datetime

import pytest
from sqlalchemy import text

OFFER = "Data analyst wanted.\nWe need Python, SQL and Docker.\n3 years of experience required.\n"
CV_LINES = ["Experience", "Data analyst, 2023 - 2024", "Skills: Python, SQL, Docker"]


@pytest.fixture
def quiz_client(make_client):
    return make_client(bank=True)


def everything(client, auth, files, owner="owner-1", kind="user"):
    """A CV, an offer, a match and a quiz of this owner; returns their identifiers."""
    headers = auth(owner, kind)
    cv = client.post("/api/cv", headers=headers, files={"file": ("cv.docx", files.docx(CV_LINES))},
                     data={"language": "en"}).json()["id"]
    offer = client.post("/api/offers", headers=headers, json={"text": OFFER}).json()["id"]
    match = client.post("/api/matches", headers=headers,
                        json={"cvId": cv, "offerId": offer, "language": "en"}).json()["id"]
    quiz = client.post("/api/quizzes", headers=headers,
                       json={"cvId": cv, "offerId": offer, "language": "en"}).json()["id"]
    client.services.preparer.drain()
    return {"cv": cv, "offer": offer, "match": match, "quiz": quiz}


def test_nothing_is_kept_for_someone_who_has_sent_nothing(client, auth):
    reply = client.get("/api/me", headers=auth("newcomer"))

    assert reply.status_code == 200
    assert reply.json() == {"id": "newcomer", "kind": "user",
                            "data": {"cvs": 0, "offers": 0, "matches": 0, "quizzes": 0},
                            "durable": {"applications": 0, "profiles": 0, "letters": 0, "resumes": 0},
                            "expiresAt": None}


def test_the_owner_sees_what_is_kept_for_them_and_when_the_first_of_it_goes(
    quiz_client, auth, files
):
    everything(quiz_client, auth, files)

    body = quiz_client.get("/api/me", headers=auth()).json()

    assert body["data"] == {"cvs": 1, "offers": 1, "matches": 1, "quizzes": 1}
    assert datetime.fromisoformat(body["expiresAt"]) > datetime.now().astimezone()


def test_a_guest_is_told_it_is_a_guest(quiz_client, auth):
    assert quiz_client.get("/api/me", headers=auth("visitor", "guest")).json()["kind"] == "guest"


def test_what_belongs_to_someone_else_is_not_counted(quiz_client, auth, files):
    everything(quiz_client, auth, files, owner="owner-1")

    mine = quiz_client.get("/api/me", headers=auth("owner-2")).json()

    assert mine["data"] == {"cvs": 0, "offers": 0, "matches": 0, "quizzes": 0}


def test_what_has_expired_is_not_counted(quiz_client, auth, files, empty_engine):
    everything(quiz_client, auth, files)
    with empty_engine.begin() as connection:
        connection.execute(text("UPDATE quizzes SET created_at = now() - interval '2 days', "
                                "expires_at = now() - interval '1 day'"))
        connection.execute(text("UPDATE matches SET created_at = now() - interval '2 days', "
                                "expires_at = now() - interval '1 day'"))

    body = quiz_client.get("/api/me", headers=auth()).json()

    assert body["data"] == {"cvs": 1, "offers": 1, "matches": 0, "quizzes": 0}


def test_it_asks_for_a_token(client):
    assert client.get("/api/me").status_code == 401


# Nobody reaches the data of another


def paths(ids):
    return [
        f"/api/cv/{ids['cv']}",
        f"/api/offers/{ids['offer']}",
        f"/api/matches/{ids['match']}",
        f"/api/quizzes/{ids['quiz']}",
        f"/api/quizzes/{ids['quiz']}/next",
        f"/api/quizzes/{ids['quiz']}/result",
        f"/api/quizzes/{ids['quiz']}/events",
    ]


@pytest.mark.parametrize("other, kind", [("owner-2", "user"), ("owner-2", "guest"), ("owner-1 ", "user")])
def test_no_one_else_reaches_anything_of_an_owner_whoever_they_are(
    quiz_client, auth, files, other, kind
):
    ids = everything(quiz_client, auth, files)

    answers = {path: quiz_client.get(path, headers=auth(other, kind)).status_code for path in paths(ids)}

    assert set(answers.values()) == {404}, answers


def test_the_same_requests_work_for_the_owner(quiz_client, auth, files):
    ids = everything(quiz_client, auth, files)
    done = {f"/api/quizzes/{ids['quiz']}/result"}  # not finished: 409, not 404

    answers = {path: quiz_client.get(path, headers=auth()).status_code for path in paths(ids)}

    assert all(code == 200 or path in done for path, code in answers.items()), answers
    assert answers[f"/api/quizzes/{ids['quiz']}/result"] == 409


def test_a_guest_and_a_user_who_happen_to_share_a_name_are_still_told_apart_by_their_token(
    quiz_client, auth, files
):
    ids = everything(quiz_client, auth, files, owner="same-name", kind="user")

    guest = quiz_client.get(f"/api/cv/{ids['cv']}", headers=auth("other-name", "guest"))

    assert guest.status_code == 404
