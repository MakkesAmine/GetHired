"""Taking a quiz through the API: prepared in the background, one question at a time with 60
seconds, and the answers, the explanations and the result shown only at the end."""

import json
import threading
import time
from datetime import datetime
from uuid import uuid4

import pytest

from api.quiz_worker import QuizPreparer
from core.llm import LlmQuota

CV_LINES = ["Experience", "Data analyst, 2023 - 2024", "Built dashboards with Python and SQL",
            "Skills: Python, SQL, Docker"]
OFFER = "Data analyst wanted.\nWe need Python, SQL and Docker.\n3 years of experience required.\n"
SECRETS = ("EXPLANATION-", "rightChoices", "right_choices")


@pytest.fixture
def quiz_client(make_client):
    return make_client(bank=True)


@pytest.fixture
def documents(quiz_client, auth, files):
    """The ids of a CV and an offer of owner-1."""
    cv = quiz_client.post("/api/cv", headers=auth(), files={"file": ("cv.docx", files.docx(CV_LINES))},
                          data={"language": "en"}).json()
    offer = quiz_client.post("/api/offers", headers=auth(), json={"text": OFFER}).json()
    return cv["id"], offer["id"]


def create(client, auth, documents, owner="owner-1", language="en", kind="user"):
    return client.post("/api/quizzes", headers=auth(owner, kind),
                       json={"cvId": documents[0], "offerId": documents[1], "language": language})


@pytest.fixture
def ready(quiz_client, auth, documents):
    """A quiz whose nine questions are prepared."""
    quiz = create(quiz_client, auth, documents).json()
    quiz_client.services.preparer.drain()
    return quiz["id"]


def ask(client, auth, quiz, owner="owner-1"):
    return client.get(f"/api/quizzes/{quiz}/next", headers=auth(owner))


def right_position(question):
    """Where the right choice is among the choices shown: it says 'right' in these questions."""
    return next(i for i, choice in enumerate(question["choices"]) if " right " in choice)


def answer(client, auth, quiz, number, choice, owner="owner-1"):
    return client.post(f"/api/quizzes/{quiz}/answers", headers=auth(owner),
                       json={"number": number, "choice": choice})


def play(client, auth, quiz, right=True):
    """Answers every question; right or always the same wrong position."""
    while (reply := ask(client, auth, quiz)).json()["state"] == "question":
        question = reply.json()["question"]
        wrong = next(i for i in range(4) if i != right_position(question))
        answer(client, auth, quiz, question["number"], right_position(question) if right else wrong)


# Starting


def test_a_quiz_is_created_and_starts_preparing(quiz_client, auth, documents):
    reply = create(quiz_client, auth, documents)

    assert reply.status_code == 201
    body = reply.json()
    assert reply.headers["location"] == f"/api/quizzes/{body['id']}"
    assert (body["status"], body["plannedCount"], body["preparedCount"], body["finished"]) == (
        "preparing", None, 0, False)
    assert datetime.fromisoformat(body["expiresAt"]) > datetime.fromisoformat(body["createdAt"])


def test_asking_twice_while_one_is_running_gives_the_same_quiz_and_prepares_it_once(
    quiz_client, auth, documents
):
    first = create(quiz_client, auth, documents)
    second = create(quiz_client, auth, documents)

    assert (first.status_code, second.status_code) == (201, 200)
    assert second.json()["id"] == first.json()["id"]
    assert quiz_client.services.preparer.waiting == 1


def test_once_prepared_the_quiz_says_what_it_will_ask(quiz_client, auth, ready):
    body = quiz_client.get(f"/api/quizzes/{ready}", headers=auth()).json()

    assert (body["status"], body["plannedCount"], body["preparedCount"], body["answeredCount"]) == (
        "ready", 9, 9, 0)
    assert sorted(body["skills"]) == ["Docker", "Python", "SQL"] and body["quotaReached"] is False


def test_a_guest_cannot_start_a_quiz_and_nothing_is_prepared(quiz_client, auth, documents):
    reply = create(quiz_client, auth, documents, kind="guest")

    assert reply.status_code == 403
    assert reply.json()["error"]["code"] == "account_required"
    assert quiz_client.services.preparer.waiting == 0


def test_the_cv_and_the_offer_must_be_yours(quiz_client, auth, documents):
    nobody = "00000000-0000-7000-8000-000000000000"
    other = create(quiz_client, auth, documents, owner="owner-2")
    no_cv = quiz_client.post("/api/quizzes", headers=auth(), json={"cvId": nobody, "offerId": documents[1]})
    no_offer = quiz_client.post("/api/quizzes", headers=auth(), json={"cvId": documents[0], "offerId": nobody})

    assert (other.status_code, other.json()["error"]["code"]) == (404, "cv_not_found")
    assert (no_cv.status_code, no_cv.json()["error"]["code"]) == (404, "cv_not_found")
    assert (no_offer.status_code, no_offer.json()["error"]["code"]) == (404, "offer_not_found")


@pytest.mark.parametrize(
    "body",
    [{"cvId": "x", "offerId": "y"}, {"cvId": "00000000-0000-7000-8000-000000000000"},
     {"cvId": "00000000-0000-7000-8000-000000000000", "offerId": "00000000-0000-7000-8000-000000000000",
      "owner": "me"}],
    ids=["not identifiers", "no offer", "an unknown field"],
)
def test_a_body_that_makes_no_sense_is_refused(quiz_client, auth, body):
    reply = quiz_client.post("/api/quizzes", headers=auth(), json=body)

    assert reply.status_code == 422 and reply.json()["error"]["code"] == "validation_error"


def test_when_too_many_quizzes_wait_the_answer_is_busy_and_the_quiz_is_not_left_hanging(
    quiz_client, auth, documents
):
    for _ in range(QuizPreparer.MAX_WAITING):
        quiz_client.services.preparer.submit(uuid4())

    reply = create(quiz_client, auth, documents)

    assert (reply.status_code, reply.json()["error"]["code"]) == (503, "busy")
    quiz_client.services.preparer.drain()
    assert create(quiz_client, auth, documents).status_code == 201  # not blocked by the failed one


# Asking questions


def test_while_nothing_is_ready_the_answer_is_to_wait(quiz_client, auth, documents):
    quiz = create(quiz_client, auth, documents).json()["id"]

    reply = ask(quiz_client, auth, quiz)

    assert reply.status_code == 202 and reply.json()["state"] == "preparing"
    assert reply.json()["question"] is None and reply.headers["retry-after"]


def test_a_question_goes_out_without_its_answer_or_its_explanation(quiz_client, auth, ready):
    reply = ask(quiz_client, auth, ready)

    assert reply.status_code == 200
    body = reply.json()
    assert body["state"] == "question"
    assert set(body["question"]) == {"number", "skill", "level", "stem", "choices", "secondsLeft"}
    assert body["question"]["number"] == 1 and body["question"]["level"] == 1
    assert len(body["question"]["choices"]) == 4 and 59 <= body["question"]["secondsLeft"] <= 60
    assert not any(word in reply.text for word in SECRETS)


def test_the_choices_are_shown_in_the_order_that_was_drawn_for_this_quiz(quiz_client, auth, ready):
    stored = quiz_client.services.quizzes.items(
        quiz_client.services.quizzes.get_any(ready).id)[0]

    shown = ask(quiz_client, auth, ready).json()["question"]["choices"]

    assert shown == [stored.choices[i] for i in stored.shuffle]


def test_reloading_gives_the_same_question_in_the_same_order_and_does_not_restart_the_time(
    quiz_client, auth, ready, clock
):
    first = ask(quiz_client, auth, ready).json()["question"]
    clock.advance(20)

    again = ask(quiz_client, auth, ready).json()["question"]

    assert (again["number"], again["choices"]) == (first["number"], first["choices"])
    assert 39 <= again["secondsLeft"] <= 40


# Answering


def test_an_answer_is_recorded_without_saying_whether_it_was_right(quiz_client, auth, ready):
    question = ask(quiz_client, auth, ready).json()["question"]

    reply = answer(quiz_client, auth, ready, 1, right_position(question))

    assert reply.status_code == 200 and reply.json() == {"number": 1, "late": False, "finished": False}
    assert ask(quiz_client, auth, ready).json()["question"]["number"] == 2


def test_only_the_question_that_is_waiting_can_be_answered(quiz_client, auth, ready):
    answer_too_early = answer(quiz_client, auth, ready, 1, 0)  # never sent
    ask(quiz_client, auth, ready)
    skipping = answer(quiz_client, auth, ready, 2, 0)
    nothing = answer(quiz_client, auth, ready, 10, 0)

    for reply in (answer_too_early, skipping, nothing):
        assert (reply.status_code, reply.json()["error"]["code"]) == (409, "not_waiting")


def test_sending_the_same_answer_again_changes_nothing_and_another_one_is_refused(
    quiz_client, auth, ready
):
    ask(quiz_client, auth, ready)
    first = answer(quiz_client, auth, ready, 1, 2)

    again = answer(quiz_client, auth, ready, 1, 2)
    different = answer(quiz_client, auth, ready, 1, 3)

    assert again.status_code == 200 and again.json() == first.json()
    assert (different.status_code, different.json()["error"]["code"]) == (409, "already_answered")


@pytest.mark.parametrize("choice", [4, -1, "a"])
def test_a_choice_that_is_not_one_of_the_four_is_refused(quiz_client, auth, ready, choice):
    ask(quiz_client, auth, ready)

    reply = answer(quiz_client, auth, ready, 1, choice)

    assert reply.status_code == 422


def test_not_answering_is_allowed(quiz_client, auth, ready):
    ask(quiz_client, auth, ready)

    assert answer(quiz_client, auth, ready, 1, None).status_code == 200


@pytest.mark.parametrize("seconds, late", [(60, False), (61, False), (62, True)])
def test_an_answer_after_the_minute_and_a_second_of_grace_is_late(
    quiz_client, auth, ready, clock, seconds, late
):
    question = ask(quiz_client, auth, ready).json()["question"]
    clock.advance(seconds)

    reply = answer(quiz_client, auth, ready, 1, right_position(question))

    assert reply.json()["late"] is late


# The result


def test_the_result_is_refused_until_everything_is_answered(quiz_client, auth, ready):
    early = quiz_client.get(f"/api/quizzes/{ready}/result", headers=auth())
    ask(quiz_client, auth, ready)
    answer(quiz_client, auth, ready, 1, 0)
    still = quiz_client.get(f"/api/quizzes/{ready}/result", headers=auth())

    assert [r.status_code for r in (early, still)] == [409, 409]
    assert early.json()["error"]["code"] == "quiz_not_finished"
    assert not any(word in early.text + still.text for word in SECRETS)


def test_nothing_that_gives_the_answers_goes_out_before_the_end(quiz_client, auth, ready):
    seen = [quiz_client.get(f"/api/quizzes/{ready}", headers=auth()).text]
    for _ in range(9):
        reply = ask(quiz_client, auth, ready)
        seen.append(reply.text)
        question = reply.json()["question"]
        seen.append(answer(quiz_client, auth, ready, question["number"], 0).text)
        if question["number"] < 9:
            seen.append(quiz_client.get(f"/api/quizzes/{ready}", headers=auth()).text)

    assert not any(word in text for text in seen for word in SECRETS)


def test_a_perfect_quiz_is_solid_on_every_skill_and_explains_every_question(quiz_client, auth, ready):
    play(quiz_client, auth, ready)

    after = ask(quiz_client, auth, ready)
    result = quiz_client.get(f"/api/quizzes/{ready}/result", headers=auth())

    assert after.json()["state"] == "finished"
    assert result.status_code == 200
    body = result.json()
    assert (body["right"], body["total"]) == (9, 9)
    assert sorted(skill["verdict"] for skill in body["skills"]) == ["solid"] * 3
    assert all(skill["label"] for skill in body["skills"])
    first = body["outcomes"][0]
    assert first["right"] is True and first["explanation"].startswith("EXPLANATION-")
    assert first["rightChoices"] == [first["yourChoice"]] and body["limits"] and body["warning"]


def test_wrong_answers_are_shown_with_what_was_right(quiz_client, auth, ready):
    play(quiz_client, auth, ready, right=False)

    body = quiz_client.get(f"/api/quizzes/{ready}/result", headers=auth()).json()

    assert body["right"] == 0 and {s["verdict"] for s in body["skills"]} == {"weak"}
    assert all(o["right"] is False and o["rightChoices"] != [o["yourChoice"]] for o in body["outcomes"])


def test_a_late_answer_does_not_count_even_if_it_was_right(quiz_client, auth, ready, clock):
    question = ask(quiz_client, auth, ready).json()["question"]
    clock.advance(90)
    answer(quiz_client, auth, ready, 1, right_position(question))
    play(quiz_client, auth, ready)

    body = quiz_client.get(f"/api/quizzes/{ready}/result", headers=auth()).json()

    assert body["right"] == 8 and body["outcomes"][0]["late"] is True and body["outcomes"][0]["right"] is False


def test_a_finished_quiz_can_be_followed_by_a_new_one(quiz_client, auth, documents, ready):
    play(quiz_client, auth, ready)

    again = create(quiz_client, auth, documents)

    assert again.status_code == 201 and again.json()["id"] != ready


# Who can see what


def test_nobody_else_can_touch_a_quiz_and_nobody_can_tell_it_exists(quiz_client, auth, ready):
    calls = [
        quiz_client.get(f"/api/quizzes/{ready}", headers=auth("owner-2")),
        ask(quiz_client, auth, ready, owner="owner-2"),
        answer(quiz_client, auth, ready, 1, 0, owner="owner-2"),
        quiz_client.get(f"/api/quizzes/{ready}/result", headers=auth("owner-2")),
        quiz_client.get(f"/api/quizzes/{ready}/events", headers=auth("owner-2")),
        quiz_client.post(f"/api/quizzes/{ready}/items/1/report", headers=auth("owner-2")),
        quiz_client.get("/api/quizzes/not-an-id", headers=auth()),
    ]

    assert [call.status_code for call in calls] == [404] * 7
    assert {call.json()["error"]["code"] for call in calls} == {"quiz_not_found"}


@pytest.mark.parametrize(
    "method, path",
    [("post", "/api/quizzes"), ("get", "/api/quizzes/x"), ("get", "/api/quizzes/x/next"),
     ("post", "/api/quizzes/x/answers"), ("get", "/api/quizzes/x/result"),
     ("get", "/api/quizzes/x/events"), ("post", "/api/quizzes/x/items/1/report")],
)
def test_every_address_of_the_quiz_asks_for_a_token(quiz_client, method, path):
    assert getattr(quiz_client, method)(path).status_code == 401


# When a question is wrong


def test_a_question_can_be_reported_once_it_has_been_answered_and_leaves_the_bank(
    quiz_client, auth, ready
):
    early = quiz_client.post(f"/api/quizzes/{ready}/items/1/report", headers=auth())
    question = ask(quiz_client, auth, ready).json()["question"]
    answer(quiz_client, auth, ready, 1, 0)

    reported = quiz_client.post(f"/api/quizzes/{ready}/items/1/report", headers=auth())
    again = quiz_client.post(f"/api/quizzes/{ready}/items/1/report", headers=auth())

    assert (early.status_code, early.json()["error"]["code"]) == (409, "not_answered")
    assert (reported.status_code, again.status_code) == (204, 204)
    served = quiz_client.services.bank.find("known:" + question["skill"], "en", 1)
    assert all(q.stem != question["stem"] for q in served)


def test_a_question_that_is_not_in_the_quiz_cannot_be_reported(quiz_client, auth, ready):
    assert quiz_client.post(f"/api/quizzes/{ready}/items/99/report", headers=auth()).status_code == 404


# When nothing can be asked


def test_a_quiz_with_no_skill_in_common_fails_and_says_why(make_client, fake_finder, auth, files):
    class NoSkill(fake_finder):
        NAMES = ()

    client = make_client(finder=NoSkill(), bank=True)
    cv = client.post("/api/cv", headers=auth(), files={"file": ("cv.docx", files.docx(CV_LINES))},
                     data={"language": "en"}).json()
    offer = client.post("/api/offers", headers=auth(), json={"text": OFFER}).json()
    quiz = create(client, auth, (cv["id"], offer["id"])).json()["id"]

    client.services.preparer.drain()

    state = client.get(f"/api/quizzes/{quiz}", headers=auth()).json()
    assert (state["status"], state["failure"]) == ("failed", "no_skill")
    assert ask(client, auth, quiz).json()["state"] == "failed"
    result = client.get(f"/api/quizzes/{quiz}/result", headers=auth())
    assert (result.status_code, result.json()["error"]["code"]) == (409, "quiz_failed")


def test_when_the_models_are_out_of_requests_the_quiz_says_so(make_client, auth, files):
    client = make_client(bank=False, write_error=LlmQuota("per day"))
    cv = client.post("/api/cv", headers=auth(), files={"file": ("cv.docx", files.docx(CV_LINES))},
                     data={"language": "en"}).json()
    offer = client.post("/api/offers", headers=auth(), json={"text": OFFER}).json()
    quiz = create(client, auth, (cv["id"], offer["id"])).json()["id"]

    client.services.preparer.drain()

    state = client.get(f"/api/quizzes/{quiz}", headers=auth()).json()
    assert (state["status"], state["failure"], state["quotaReached"]) == ("failed", "nothing_prepared", True)


# Live progress


def events(client, auth, quiz):
    with client.stream("GET", f"/api/quizzes/{quiz}/events", headers=auth()) as reply:
        assert reply.headers["content-type"].startswith("text/event-stream")
        found, name = [], None
        for line in reply.iter_lines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                found.append((name, json.loads(line[6:])))
        return found


def test_the_progress_is_sent_as_the_questions_get_ready_and_ends_when_it_is_over(
    quiz_client, auth, documents
):
    quiz = create(quiz_client, auth, documents).json()["id"]
    threading.Timer(0.3, quiz_client.services.preparer.drain).start()

    found = events(quiz_client, auth, quiz)

    assert found[0][0] == "progress" and found[0][1]["status"] == "preparing"
    assert found[-1][0] == "done" and found[-1][1]["status"] == "ready"
    assert found[-1][1]["prepared"] == 9 and found[-1][1]["planned"] == 9
    prepared = [data["prepared"] for name, data in found if name == "progress"]
    assert prepared == sorted(prepared)  # never goes back
    # The skills are chosen after the page is shown: the news carry them.
    assert found[-1][1]["skills"] and len(found[-1][1]["skills"]) == 3


def test_a_quiz_that_failed_ends_its_stream_with_a_failure(make_client, auth, files):
    client = make_client(bank=False, write_error=LlmQuota("per day"))
    cv = client.post("/api/cv", headers=auth(), files={"file": ("cv.docx", files.docx(CV_LINES))},
                     data={"language": "en"}).json()
    offer = client.post("/api/offers", headers=auth(), json={"text": OFFER}).json()
    quiz = create(client, auth, (cv["id"], offer["id"])).json()["id"]
    client.services.preparer.drain()

    found = events(client, auth, quiz)

    assert found[-1][0] == "failed" and found[-1][1]["failure"] == "nothing_prepared"


def test_the_stream_gives_up_after_a_while_instead_of_waiting_for_ever(quiz_client, auth, documents):
    quiz_client.services.stream_limit_seconds = 0.2
    quiz = create(quiz_client, auth, documents).json()["id"]  # nobody prepares it

    started = time.monotonic()
    found = events(quiz_client, auth, quiz)

    assert found[-1][0] == "timeout" and time.monotonic() - started < 3
