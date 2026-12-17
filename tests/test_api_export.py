"""Download everything that is kept about you, in one file (and nothing that gives away a quiz that is not
finished, or anything of anyone else)."""

import json

import pytest

from tests.test_api_quizzes import answer, ask, create, play

CV_LINES = ["Experience", "Data analyst, 2023 - 2024", "Skills: Python, SQL, Docker"]
OFFER = "Data analyst wanted.\nWe need Python, SQL and Docker.\n3 years of experience required.\n"


@pytest.fixture
def quiz_client(make_client):
    return make_client(bank=True)


def send(client, auth, files, owner="owner-1"):
    headers = auth(owner)
    cv = client.post("/api/cv", headers=headers, files={"file": ("cv.docx", files.docx(CV_LINES))},
                     data={"language": "en"}).json()["id"]
    offer = client.post("/api/offers", headers=headers, json={"text": OFFER}).json()["id"]
    match = client.post("/api/matches", headers=headers,
                        json={"cvId": cv, "offerId": offer, "language": "en"}).json()["id"]
    return cv, offer, match


def export(client, auth, owner="owner-1"):
    return client.get("/api/me/export", headers=auth(owner))


def test_the_file_holds_what_was_sent_and_saved(client, auth, files):
    cv, offer, match = send(client, auth, files)
    client.put("/api/profile", headers=auth(), json={"fullName": "Camille Exemple"})

    reply = export(client, auth)

    assert reply.status_code == 200
    assert reply.headers["content-disposition"] == 'attachment; filename="gethired-data.json"'
    data = reply.json()
    assert data["profile"]["fullName"] == "Camille Exemple"
    assert [item["id"] for item in data["cvs"]] == [cv]
    assert "Data analyst" in data["cvs"][0]["text"] and data["cvs"][0]["report"]["advice"]
    assert [item["id"] for item in data["offers"]] == [offer] and data["offers"][0]["text"] == OFFER.strip()
    assert [item["id"] for item in data["matches"]] == [match] and data["quizzes"] == []
    assert data["exportedAt"]


def test_nobody_else_s_data_is_in_it(client, auth, files):
    send(client, auth, files, owner="owner-2")
    client.put("/api/profile", headers=auth("owner-2"), json={"fullName": "Someone Else"})

    data = export(client, auth).json()

    assert data["cvs"] == data["offers"] == data["matches"] == [] and data["profile"]["fullName"] == ""
    assert "Someone Else" not in json.dumps(data)


def test_a_quiz_that_is_not_finished_gives_no_question_and_so_no_answer(quiz_client, auth, files):
    cv, offer, _ = send(quiz_client, auth, files)
    quiz = create(quiz_client, auth, (cv, offer)).json()["id"]
    quiz_client.services.preparer.drain()
    question = ask(quiz_client, auth, quiz).json()["question"]
    answer(quiz_client, auth, quiz, question["number"], 0)

    data = export(quiz_client, auth).json()

    assert [item["id"] for item in data["quizzes"]] == [quiz]
    assert data["quizzes"][0]["finished"] is False and data["quizzes"][0]["questions"] == []
    assert question["stem"] not in json.dumps(data) and "EXPLANATION-" not in json.dumps(data)


def test_a_finished_quiz_gives_its_questions_answers_and_explanations(quiz_client, auth, files):
    cv, offer, _ = send(quiz_client, auth, files)
    quiz = create(quiz_client, auth, (cv, offer)).json()["id"]
    quiz_client.services.preparer.drain()
    play(quiz_client, auth, quiz)

    item = export(quiz_client, auth).json()["quizzes"][0]

    assert item["finished"] is True and len(item["questions"]) == 9
    first = item["questions"][0]
    assert set(first) == {"number", "skill", "level", "stem", "choices", "yourChoice", "rightChoices",
                          "late", "explanation"}
    assert first["yourChoice"] in first["choices"] and first["rightChoices"]


def test_a_guest_has_no_export(client, auth):
    reply = client.get("/api/me/export", headers=auth("visitor", "guest"))

    assert reply.status_code == 403 and reply.json()["error"]["code"] == "account_required"


def test_asking_for_it_again_and_again_is_slowed_down(client, auth):
    codes = [export(client, auth).status_code for _ in range(12)]

    assert codes[:10] == [200] * 10 and codes[-1] == 429
