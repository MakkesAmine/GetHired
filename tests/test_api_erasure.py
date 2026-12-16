"""Erasing everything that is kept about a person, at their request."""

import pytest
from sqlalchemy import text

OFFER = "Data analyst wanted.\nWe need Python, SQL and Docker.\n3 years of experience required.\n"
CV_LINES = ["Experience", "Data analyst, 2023 - 2024", "Skills: Python, SQL, Docker"]
TABLES = ("cvs", "offers", "matches", "quizzes", "quiz_items")


@pytest.fixture
def quiz_client(make_client):
    return make_client(bank=True)


def fill(client, auth, files, owner="owner-1"):
    headers = auth(owner)
    cv = client.post("/api/cv", headers=headers, files={"file": ("cv.docx", files.docx(CV_LINES))},
                     data={"language": "en"}).json()["id"]
    offer = client.post("/api/offers", headers=headers, json={"text": OFFER}).json()["id"]
    client.post("/api/matches", headers=headers, json={"cvId": cv, "offerId": offer, "language": "en"})
    quiz = client.post("/api/quizzes", headers=headers,
                       json={"cvId": cv, "offerId": offer, "language": "en"}).json()["id"]
    client.services.preparer.drain()
    return cv, offer, quiz


def counts(engine, owner="owner-1"):
    with engine.connect() as connection:
        found = {t: connection.execute(text(f"SELECT count(*) FROM {t} WHERE owner_id = :o"), {"o": owner}).scalar()
                 for t in ("cvs", "offers", "matches", "quizzes")}
        found["quiz_items"] = connection.execute(text(
            "SELECT count(*) FROM quiz_items WHERE quiz_id IN (SELECT id FROM quizzes WHERE owner_id = :o)"),
            {"o": owner}).scalar()
    return found


def erase(client, auth, owner="owner-1"):
    return client.delete("/api/me/data", headers=auth(owner))


def test_everything_kept_about_the_person_is_erased_and_counted(quiz_client, auth, files, empty_engine):
    cv, offer, quiz = fill(quiz_client, auth, files)

    reply = erase(quiz_client, auth)

    assert reply.status_code == 200
    assert reply.json() == {"deleted": {"cvs": 1, "offers": 1, "matches": 1, "quizzes": 1}}
    assert set(counts(empty_engine).values()) == {0}  # the questions of the quiz went with it
    assert quiz_client.get("/api/me", headers=auth()).json()["data"] == {
        "cvs": 0, "offers": 0, "matches": 0, "quizzes": 0}
    for path in (f"/api/cv/{cv}", f"/api/offers/{offer}", f"/api/quizzes/{quiz}"):
        assert quiz_client.get(path, headers=auth()).status_code == 404


def test_erasing_twice_is_harmless(quiz_client, auth, files):
    fill(quiz_client, auth, files)
    erase(quiz_client, auth)

    again = erase(quiz_client, auth)

    assert again.status_code == 200 and again.json() == {
        "deleted": {"cvs": 0, "offers": 0, "matches": 0, "quizzes": 0}}


def test_the_data_of_other_people_is_not_touched(quiz_client, auth, files, empty_engine):
    fill(quiz_client, auth, files, owner="owner-1")
    cv, *_ = fill(quiz_client, auth, files, owner="owner-2")

    erase(quiz_client, auth, owner="owner-1")

    assert set(counts(empty_engine, "owner-1").values()) == {0}
    assert counts(empty_engine, "owner-2") == {"cvs": 1, "offers": 1, "matches": 1, "quizzes": 1, "quiz_items": 9}
    assert quiz_client.get(f"/api/cv/{cv}", headers=auth("owner-2")).status_code == 200


def test_what_has_expired_but_is_still_there_is_erased_too(quiz_client, auth, files, empty_engine):
    fill(quiz_client, auth, files)
    with empty_engine.begin() as connection:
        for table in ("quizzes", "matches", "offers", "cvs"):
            connection.execute(text(f"UPDATE {table} SET created_at = now() - interval '2 days', "
                                    "expires_at = now() - interval '1 day'"))

    reply = erase(quiz_client, auth)

    assert reply.json()["deleted"] == {"cvs": 1, "offers": 1, "matches": 1, "quizzes": 1}
    assert set(counts(empty_engine).values()) == {0}


def test_the_questions_of_the_bank_are_not_about_anyone_and_stay(quiz_client, auth, files, empty_engine):
    fill(quiz_client, auth, files)
    with empty_engine.connect() as connection:
        before = connection.execute(text("SELECT count(*) FROM questions")).scalar()

    erase(quiz_client, auth)

    with empty_engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM questions")).scalar() == before > 0


def test_a_quiz_that_was_waiting_to_be_prepared_does_not_break_the_worker_when_it_is_erased(
    quiz_client, auth, files
):
    headers = auth()
    cv = quiz_client.post("/api/cv", headers=headers, files={"file": ("cv.docx", files.docx(CV_LINES))},
                          data={"language": "en"}).json()["id"]
    offer = quiz_client.post("/api/offers", headers=headers, json={"text": OFFER}).json()["id"]
    quiz_client.post("/api/quizzes", headers=headers, json={"cvId": cv, "offerId": offer, "language": "en"})

    erase(quiz_client, auth)

    quiz_client.services.preparer.drain()  # the quiz it was told about is gone: nothing to do, no error


def test_it_needs_a_token_and_the_right_method(client):
    assert client.delete("/api/me/data").status_code == 401
    assert client.get("/api/me/data").status_code == 405


def test_the_erasure_is_not_held_back_by_the_limits_of_use(make_client, auth, files):
    client = make_client(limit_cv=1)
    client.post("/api/cv", headers=auth(), files={"file": ("cv.docx", files.docx(CV_LINES))},
                data={"language": "en"})
    refused = client.post("/api/cv", headers=auth(), files={"file": ("cv.docx", files.docx(CV_LINES))},
                          data={"language": "en"})

    assert refused.status_code == 429
    assert client.delete("/api/me/data", headers=auth()).json()["deleted"]["cvs"] == 1
