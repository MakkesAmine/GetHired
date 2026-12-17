"""Rewriting the weak lines of a CV: for accounts, counted against the free quota, kept with the CV."""

import json
from datetime import timedelta

import pytest

from core.llm import LlmQuota
from tests.conftest import CV_LINES, EMAIL, PHONE, Files

# The sample CV plus two weak lines: no action verb, no figure.
WEAK_CV = CV_LINES[:6] + ["- monthly sales reports in Python for the whole team", "- backups of the servers with Docker"] + CV_LINES[6:]
BETTER = {1: "Produced monthly sales reports in Python for the whole team", 2: "Managed server backups with Docker"}


class Writer:
    """Stands for the model: the same reply each time, or the given ones in turn."""

    model = "fake/writer"

    def __init__(self, *replies, error=None):
        self.replies, self.error, self.asked = list(replies) or [BETTER], error, []

    def __call__(self, prompt, schema=None):
        self.asked.append(prompt)
        if self.error:
            raise self.error
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, str):
            return reply
        return json.dumps({"rewrites": [{"id": i, "text": text} for i, text in reply.items()]})


@pytest.fixture
def app(make_client, auth, upload):
    """`app(writer, **settings)`: a client with a CV that has weak lines, and the CV's identifier."""

    def make(writer=None, owner="owner-1", **settings):
        client = make_client(writer=writer or Writer(), **settings)
        cv = upload(Files.docx(WEAK_CV), owner=owner, the_client=client).json()["id"]
        return client, cv

    return make


def post(client, cv, auth, owner="owner-1", kind="user"):
    return client.post(f"/api/cv/{cv}/rewrites", headers=auth(owner, kind))


def test_an_account_gets_a_proposal_for_each_weak_line(app, auth):
    client, cv = app()

    reply = post(client, cv, auth)

    assert reply.status_code == 201
    body = reply.json()
    assert [line["line"] for line in body["lines"]] == [
        "monthly sales reports in Python for the whole team", "backups of the servers with Docker",
    ]
    assert body["lines"][0] == {
        "line": "monthly sales reports in Python for the whole team",
        "problems": ["no_action_verb", "no_figure"],
        "suggestion": BETTER[1], "status": "verified", "reasons": [], "choice": None, "text": None,
    }
    assert body["model"] == "fake/writer"


def test_nothing_that_names_the_person_is_sent(app, auth):
    writer = Writer()
    client, cv = app(writer)

    post(client, cv, auth)

    for secret in (EMAIL, PHONE, "Camille"):
        assert secret not in writer.asked[0]


def test_asking_again_gives_back_what_was_kept_and_costs_nothing(app, auth):
    writer = Writer()
    client, cv = app(writer)
    first = post(client, cv, auth).json()

    again = post(client, cv, auth)

    assert again.status_code == 200 and again.json() == first and len(writer.asked) == 1
    assert client.get(f"/api/cv/{cv}/rewrites", headers=auth()).json() == first


def test_it_is_for_accounts_and_for_their_own_cv(app, auth):
    client, cv = app()
    post(client, cv, auth)

    assert post(client, cv, auth, kind="guest").json()["error"]["code"] == "account_required"
    assert post(client, cv, auth, "owner-2").json()["error"]["code"] == "cv_not_found"
    assert client.get(f"/api/cv/{cv}/rewrites", headers=auth("owner-2")).status_code == 404


def test_a_cv_with_nothing_weak_asks_nothing_and_charges_nothing(make_client, auth, upload):
    writer = Writer()
    client = make_client(writer=writer, writing_rewrites_per_person=1)
    strong = upload(Files.docx(), the_client=client).json()["id"]

    reply = post(client, strong, auth)

    assert reply.status_code == 409 and reply.json()["error"]["code"] == "nothing_to_rewrite"
    assert writer.asked == [] and client.services.usage.of_owner("owner-1") == []


# Quota --------------------------------------------------------------------


def test_a_person_has_a_number_of_rewrites_a_day(app, auth, upload, clock):
    client, cv = app(writing_rewrites_per_person=1)
    post(client, cv, auth)
    second = upload(Files.docx(WEAK_CV), the_client=client).json()["id"]

    refused = post(client, second, auth)

    assert refused.status_code == 429 and refused.json()["error"]["code"] == "daily_limit"
    midnight = (clock() + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    assert int(refused.headers["retry-after"]) == int((midnight - clock()).total_seconds())


def test_the_whole_service_has_a_number_of_calls_a_day_and_refuses_without_charging_the_person(app, auth, upload):
    client, cv = app(writing_requests_per_day=1)
    post(client, cv, auth)
    theirs = upload(Files.docx(WEAK_CV), owner="owner-2", the_client=client).json()["id"]

    refused = post(client, theirs, auth, "owner-2")

    assert refused.status_code == 503 and refused.json()["error"]["code"] == "writing_quota"
    assert client.services.usage.of_owner("owner-2") == []


def test_the_repair_call_is_counted(app, auth):
    writer = Writer({1: "Produced reports 40% faster", 2: BETTER[2]}, {1: BETTER[1]})
    client, cv = app(writer)

    body = post(client, cv, auth).json()

    assert len(writer.asked) == 2 and body["lines"][0]["status"] == "verified"
    assert client.services.usage.requests_today("fake/writer", client.services.clock().date()) == 2


def test_no_repair_beyond_the_daily_calls_and_the_invention_is_not_shown(app, auth):
    writer = Writer({1: "Produced reports 40% faster", 2: BETTER[2]})
    client, cv = app(writer, writing_requests_per_day=1)

    body = post(client, cv, auth).json()

    assert len(writer.asked) == 1
    assert body["lines"][0]["status"] == "refused" and body["lines"][0]["suggestion"] is None
    assert body["lines"][0]["reasons"] == [{"kind": "number", "found": "40%"}]


@pytest.mark.parametrize(
    ("writer", "status", "code"),
    [
        (Writer(error=LlmQuota("HTTP 429")), 503, "writing_quota"),
        (Writer(error=RuntimeError("HTTP 500")), 502, "model_failed"),
        (Writer(error=TimeoutError()), 502, "model_failed"),
        (Writer("this is not the shape asked for"), 502, "model_failed"),
    ],
)
def test_a_model_that_fails_is_said_and_not_charged_to_the_person(app, auth, writer, status, code):
    client, cv = app(writer)

    reply = post(client, cv, auth)

    assert reply.status_code == status and reply.json()["error"]["code"] == code
    assert client.services.usage.of_owner("owner-1") == []
    assert client.get(f"/api/cv/{cv}/rewrites", headers=auth()).status_code == 404


def test_without_a_model_the_address_says_so(make_client, auth, upload):
    client = make_client(writer=None)
    cv = upload(Files.docx(WEAK_CV), the_client=client).json()["id"]

    assert post(client, cv, auth).json()["error"]["code"] == "model_unavailable"


# What the person does with them -------------------------------------------


def test_a_line_can_be_accepted_edited_or_refused(app, auth):
    client, cv = app()
    kept = post(client, cv, auth).json()
    address = f"/api/rewrites/{kept['id']}/lines"

    client.patch(f"{address}/0", headers=auth(), json={"choice": "accepted", "text": "  Produced 12 sales reports  "})
    reply = client.patch(f"{address}/1", headers=auth(), json={"choice": "rejected"})

    lines = reply.json()["lines"]
    assert (lines[0]["choice"], lines[0]["text"]) == ("accepted", "Produced 12 sales reports")
    assert (lines[1]["choice"], lines[1]["text"]) == ("rejected", None)


def test_accepting_needs_a_sentence(app, auth):
    client, cv = app(Writer({1: "Produced reports 40% faster", 2: BETTER[2]}), writing_requests_per_day=1)
    kept = post(client, cv, auth).json()

    reply = client.patch(f"/api/rewrites/{kept['id']}/lines/0", headers=auth(), json={"choice": "accepted"})

    assert reply.status_code == 422


def test_what_does_not_exist_or_is_not_theirs_is_not_found(app, auth):
    client, cv = app()
    kept = post(client, cv, auth).json()
    choose = {"choice": "rejected"}

    assert client.patch(f"/api/rewrites/{kept['id']}/lines/9", headers=auth(), json=choose).status_code == 404
    assert client.patch(f"/api/rewrites/{kept['id']}/lines/0", headers=auth("owner-2"), json=choose).status_code == 404
    assert client.delete(f"/api/rewrites/{kept['id']}", headers=auth("owner-2")).status_code == 404


def test_removed_proposals_can_be_asked_again(app, auth):
    writer = Writer()
    client, cv = app(writer)
    kept = post(client, cv, auth).json()

    assert client.delete(f"/api/rewrites/{kept['id']}", headers=auth()).status_code == 204
    assert post(client, cv, auth).status_code == 201 and len(writer.asked) == 2


# Life of the data ---------------------------------------------------------


def test_they_are_in_the_download_and_go_with_the_analyses(app, auth):
    client, cv = app()
    post(client, cv, auth)

    exported = client.get("/api/me/export", headers=auth()).json()
    assert [r["lines"][0]["suggestion"] for r in exported["rewrites"]] == [BETTER[1]]
    assert exported["writingUsage"][0]["uses"] == 1

    client.delete("/api/me/data", headers=auth())
    assert client.get("/api/me/export", headers=auth()).json()["rewrites"] == []


def test_deleting_everything_leaves_no_count_about_the_person_but_keeps_the_total(app, auth):
    client, cv = app()
    post(client, cv, auth)

    client.delete("/api/me/all", headers=auth())

    today = client.services.clock().date()
    assert client.services.usage.of_owner("owner-1") == []
    assert client.services.usage.requests_today("fake/writer", today) == 1


def test_old_counts_are_purged(app, auth, clock):
    client, cv = app()
    post(client, cv, auth)

    assert client.services.usage.purge(clock().date() + timedelta(days=8)) == 2  # the person's and the total


def test_the_extractor_runs_in_the_bounded_pool_and_a_busy_server_charges_nobody(app, auth):
    client, cv = app(parallel=1, wait=0.02)
    client.services.work._places.acquire()  # someone else is reading a CV

    reply = post(client, cv, auth)

    assert reply.status_code == 503 and reply.json()["error"]["code"] == "busy"
    assert client.services.usage.of_owner("owner-1") == []
    assert client.get(f"/api/cv/{cv}/rewrites", headers=auth()).status_code == 404
