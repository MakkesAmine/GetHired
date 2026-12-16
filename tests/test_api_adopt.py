"""A guest who creates an account keeps what they sent: the interface, which has seen both the guest
session and the new account, signs a token that says "this user takes over that guest"."""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import text

CV_LINES = ["Experience", "Data analyst, 2023 - 2024", "Skills: Python, SQL, Docker"]
OFFER = "Data analyst wanted.\nWe need Python, SQL and Docker.\n3 years of experience required.\n"


def headers(make_token, sub, kind="user", adopt=None):
    return {"Authorization": f"Bearer {make_token(sub=sub, kind=kind, adopt=adopt)}"}


def send_everything(client, make_token, files, guest="visitor-1"):
    """A CV, an offer and their comparison, sent as a guest."""
    head = headers(make_token, guest, "guest")
    cv = client.post("/api/cv", headers=head, files={"file": ("cv.docx", files.docx(CV_LINES))},
                     data={"language": "en"}).json()["id"]
    offer = client.post("/api/offers", headers=head, json={"text": OFFER}).json()["id"]
    match = client.post("/api/matches", headers=head,
                        json={"cvId": cv, "offerId": offer, "language": "en"}).json()["id"]
    return cv, offer, match


def adopt(client, make_token, user="user-9", guest="visitor-1"):
    return client.post("/api/me/adopt", headers=headers(make_token, user, adopt=guest))


def test_what_a_guest_sent_becomes_the_account_s_and_the_corrections_unlock(client, make_token, files):
    cv, offer, match = send_everything(client, make_token, files)

    reply = adopt(client, make_token)

    assert reply.status_code == 200
    assert reply.json() == {"moved": {"cvs": 1, "offers": 1, "matches": 1, "quizzes": 0}}
    mine = headers(make_token, "user-9")
    body = client.get(f"/api/cv/{cv}", headers=mine).json()
    assert body["adviceLocked"] is False and len(body["advice"]) == body["adviceCount"] > 0
    assert client.get(f"/api/offers/{offer}", headers=mine).status_code == 200
    assert client.get(f"/api/matches/{match}", headers=mine).status_code == 200


def test_the_guest_no_longer_reaches_it(client, make_token, files):
    cv, _, _ = send_everything(client, make_token, files)

    adopt(client, make_token)

    assert client.get(f"/api/cv/{cv}", headers=headers(make_token, "visitor-1", "guest")).status_code == 404


def test_it_is_kept_as_long_as_an_account_is_kept(client, make_token, files):
    cv, _, _ = send_everything(client, make_token, files)

    adopt(client, make_token)

    body = client.get(f"/api/cv/{cv}", headers=headers(make_token, "user-9")).json()
    kept = datetime.fromisoformat(body["expiresAt"]) - datetime.fromisoformat(body["createdAt"])
    assert abs(kept - timedelta(days=30)) < timedelta(minutes=1)


def test_taking_over_twice_moves_nothing_the_second_time(client, make_token, files):
    send_everything(client, make_token, files)

    adopt(client, make_token)
    again = adopt(client, make_token)

    assert again.status_code == 200 and sum(again.json()["moved"].values()) == 0


def test_what_the_account_already_has_stays_and_the_guest_s_comes_with_it(client, make_token, files):
    send_everything(client, make_token, files, guest="visitor-1")
    own = client.post("/api/cv", headers=headers(make_token, "user-9"),
                      files={"file": ("cv.docx", files.docx(CV_LINES))}, data={"language": "en"}).json()["id"]

    adopt(client, make_token)

    counts = client.get("/api/me", headers=headers(make_token, "user-9")).json()["data"]
    assert counts["cvs"] == 2 and counts["offers"] == 1 and counts["matches"] == 1
    assert client.get(f"/api/cv/{own}", headers=headers(make_token, "user-9")).status_code == 200


def test_other_guests_are_left_alone(client, make_token, files):
    other_cv, _, _ = send_everything(client, make_token, files, guest="visitor-2")
    send_everything(client, make_token, files, guest="visitor-1")

    adopt(client, make_token)

    assert client.get(f"/api/cv/{other_cv}", headers=headers(make_token, "visitor-2", "guest")).status_code == 200


def test_what_has_already_expired_is_not_brought_back(client, make_token, files, empty_engine):
    send_everything(client, make_token, files)
    with empty_engine.begin() as connection:
        connection.execute(text("UPDATE cvs SET created_at = now() - interval '2 days', "
                                "expires_at = now() - interval '1 day'"))

    reply = adopt(client, make_token)

    assert reply.json()["moved"]["cvs"] == 0
    assert client.get("/api/me", headers=headers(make_token, "user-9")).json()["data"]["cvs"] == 0


def test_taking_over_yourself_changes_nothing(client, make_token, files):
    send_everything(client, make_token, files, guest="user-9")

    reply = adopt(client, make_token, user="user-9", guest="user-9")

    assert reply.status_code == 200 and sum(reply.json()["moved"].values()) == 0


def test_there_must_be_something_to_take_over(client, make_token):
    reply = client.post("/api/me/adopt", headers=headers(make_token, "user-9"))

    assert reply.status_code == 400 and reply.json()["error"]["code"] == "nothing_to_adopt"


def test_a_guest_cannot_take_over_anything(client, make_token, files):
    cv, _, _ = send_everything(client, make_token, files)

    reply = client.post("/api/me/adopt", headers=headers(make_token, "visitor-2", "guest", adopt="visitor-1"))

    assert reply.status_code == 401 and reply.json()["error"]["code"] == "invalid_token"
    assert client.get(f"/api/cv/{cv}", headers=headers(make_token, "visitor-1", "guest")).status_code == 200


@pytest.mark.parametrize("claim", ["", "   ", "x" * 129, 7, ["visitor-1"]])
def test_a_badly_formed_claim_is_refused(client, make_token, claim):
    reply = client.post("/api/me/adopt", headers=headers(make_token, "user-9", adopt=claim))

    assert reply.status_code == 401 and reply.json()["error"]["code"] == "invalid_token"


def test_a_comparison_whose_offer_has_expired_goes_with_it_and_the_rest_still_moves(
    client, make_token, files, empty_engine
):
    cv, _, match = send_everything(client, make_token, files)
    with empty_engine.begin() as connection:
        connection.execute(text("UPDATE offers SET created_at = now() - interval '2 days', "
                                "expires_at = now() - interval '1 day'"))

    reply = adopt(client, make_token)

    assert reply.status_code == 200 and reply.json()["moved"]["cvs"] == 1
    mine = headers(make_token, "user-9")
    assert client.get(f"/api/cv/{cv}", headers=mine).status_code == 200
    assert client.get(f"/api/matches/{match}", headers=mine).status_code == 404


def test_a_quiz_that_was_already_there_moves_with_its_cv(make_client, make_token, files):
    client = make_client(bank=True)
    cv, offer, _ = send_everything(client, make_token, files)
    quiz = client.post("/api/quizzes", headers=headers(make_token, "visitor-1"),
                       json={"cvId": cv, "offerId": offer, "language": "en"}).json()["id"]
    client.services.preparer.drain()

    reply = adopt(client, make_token)

    assert reply.json()["moved"]["quizzes"] == 1
    assert client.get(f"/api/quizzes/{quiz}", headers=headers(make_token, "user-9")).status_code == 200
