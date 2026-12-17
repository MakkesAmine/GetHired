"""The applications an account follows: kept until removed, seen by nobody else, with the history of their
statuses, from which the dashboard counts."""

import pytest
from sqlalchemy import text

OFFER = "Data analyst wanted.\nWe need Python, SQL and Docker.\n3 years of experience required.\n"
CV_LINES = ["Experience", "Data analyst, 2023 - 2024", "Skills: Python, SQL, Docker"]
NEW = {"company": "Société Exemple", "title": "Data analyst junior"}


def create(client, auth, owner="owner-1", **changes):
    return client.post("/api/applications", headers=auth(owner), json={**NEW, **changes})


def read(client, auth, identifier, owner="owner-1"):
    return client.get(f"/api/applications/{identifier}", headers=auth(owner))


def change(client, auth, identifier, owner="owner-1", **changes):
    return client.patch(f"/api/applications/{identifier}", headers=auth(owner), json=changes)


def listed(client, auth, owner="owner-1"):
    return client.get("/api/applications", headers=auth(owner)).json()["items"]


def a_match(client, auth, files, owner="owner-1"):
    headers = auth(owner)
    cv = client.post("/api/cv", headers=headers, files={"file": ("cv.docx", files.docx(CV_LINES))},
                     data={"language": "en"}).json()["id"]
    offer = client.post("/api/offers", headers=headers, json={"text": OFFER}).json()["id"]
    match = client.post("/api/matches", headers=headers,
                        json={"cvId": cv, "offerId": offer, "language": "en"}).json()
    return cv, match


def test_a_new_application_starts_to_apply_with_its_history(client, auth):
    reply = create(client, auth)

    assert reply.status_code == 201
    body = reply.json()
    assert reply.headers["location"] == f"/api/applications/{body['id']}"
    assert (body["company"], body["status"], body["appliedOn"], body["match"], body["matchScore"]) == (
        "Société Exemple", "to_apply", None, None, None)
    assert [(e["fromStatus"], e["toStatus"]) for e in body["events"]] == [(None, "to_apply")]
    assert [item["id"] for item in listed(client, auth)] == [body["id"]]
    assert "offerText" not in listed(client, auth)[0] and "notes" not in listed(client, auth)[0]


def test_sending_one_notes_the_day(client, auth):
    assert create(client, auth, status="sent").json()["appliedOn"] == "2026-12-15"
    later = create(client, auth).json()

    body = change(client, auth, later["id"], status="sent").json()

    assert body["appliedOn"] == "2026-12-15"


def test_a_day_that_was_given_is_kept(client, auth):
    body = create(client, auth, status="sent", appliedOn="2026-12-01").json()

    assert body["appliedOn"] == "2026-12-01"


def test_changing_the_status_adds_to_the_history_and_other_changes_do_not(client, auth):
    identifier = create(client, auth).json()["id"]

    change(client, auth, identifier, status="sent")
    change(client, auth, identifier, notes="rappeler lundi")
    change(client, auth, identifier, status="sent")
    body = change(client, auth, identifier, status="interview").json()

    assert [(e["fromStatus"], e["toStatus"]) for e in body["events"]] == [
        (None, "to_apply"), ("to_apply", "sent"), ("sent", "interview")]
    assert body["notes"] == "rappeler lundi" and body["company"] == "Société Exemple"


def test_a_date_can_be_cleared(client, auth):
    identifier = create(client, auth, nextAction="Call", nextActionOn="2026-12-20").json()["id"]

    body = change(client, auth, identifier, nextActionOn=None).json()

    assert body["nextActionOn"] is None and body["nextAction"] == "Call"


@pytest.mark.parametrize(
    "changes",
    [
        {"company": ""},
        {"company": "   "},
        {"company": None},
        {"title": "x" * 201},
        {"status": "hired"},
        {"url": "javascript:alert(1)"},
        {"notes": "x" * 5001},
        {"offerText": "x" * 20_001},
        {"nextActionOn": "next week"},
        {"matchScore": 100},  # only the server says what a match was worth
        {"ownerId": "owner-2"},
    ],
)
def test_what_does_not_fit_is_refused_and_changes_nothing(client, auth, changes):
    identifier = create(client, auth).json()["id"]

    reply = change(client, auth, identifier, **changes)

    assert reply.status_code == 422 and reply.json()["error"]["code"] == "validation_error"
    body = read(client, auth, identifier).json()
    assert body["company"] == "Société Exemple" and body["status"] == "to_apply"


def test_a_company_and_a_title_are_needed(client, auth):
    reply = client.post("/api/applications", headers=auth(), json={"company": "A"})

    assert reply.status_code == 422


def test_a_guest_cannot_follow_applications(client, auth):
    guest = auth("visitor", "guest")
    for reply in (
        client.get("/api/applications", headers=guest),
        client.get("/api/applications/stats", headers=guest),
        client.post("/api/applications", headers=guest, json=NEW),
    ):
        assert reply.status_code == 403 and reply.json()["error"]["code"] == "account_required"


def test_nobody_reaches_another_person_s_application(client, auth):
    identifier = create(client, auth).json()["id"]

    assert read(client, auth, identifier, "owner-2").status_code == 404
    assert change(client, auth, identifier, "owner-2", status="sent").status_code == 404
    assert client.delete(f"/api/applications/{identifier}", headers=auth("owner-2")).status_code == 404
    assert listed(client, auth, "owner-2") == []
    assert read(client, auth, identifier).json()["status"] == "to_apply"


def test_an_address_that_is_not_an_identifier_is_not_found(client, auth):
    assert read(client, auth, "not-an-id").status_code == 404


def test_removing_one_removes_its_history(client, auth, empty_engine):
    identifier = create(client, auth).json()["id"]

    assert client.delete(f"/api/applications/{identifier}", headers=auth()).status_code == 204
    assert read(client, auth, identifier).status_code == 404
    with empty_engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM application_events")).scalar_one() == 0


def test_a_comparison_brings_its_score_and_the_text_of_the_offer(client, auth, files):
    cv, match = a_match(client, auth, files)

    body = create(client, auth, matchId=match["id"]).json()

    assert body["match"] == {"id": match["id"], "cvId": cv}
    assert body["matchScore"] == match["score"] and body["offerText"] == OFFER.strip()


def test_another_person_s_comparison_is_not_found(client, auth, files):
    _, match = a_match(client, auth, files, owner="owner-2")

    for identifier in (match["id"], "00000000-0000-7000-8000-000000000000"):
        reply = create(client, auth, matchId=identifier)
        assert reply.status_code == 404 and reply.json()["error"]["code"] == "match_not_found"
    assert listed(client, auth) == []


def test_when_the_comparison_expires_the_application_stays_with_what_it_copied(client, auth, files, empty_engine):
    _, match = a_match(client, auth, files)
    identifier = create(client, auth, matchId=match["id"]).json()["id"]
    with empty_engine.begin() as connection:
        connection.execute(text("UPDATE cvs SET created_at = now() - interval '3 days', expires_at = now() - interval '1 day'"))
        connection.execute(text("UPDATE offers SET created_at = now() - interval '3 days', expires_at = now() - interval '1 day'"))
        connection.execute(text("UPDATE matches SET created_at = now() - interval '3 days', expires_at = now() - interval '1 day'"))

    client.services.analyses.purge_expired()

    body = read(client, auth, identifier).json()
    assert body["match"] is None and body["matchScore"] == match["score"] and body["offerText"] == OFFER.strip()


def test_there_is_a_most(client, auth):
    client.services.applications.cap = 2
    create(client, auth)
    create(client, auth)

    reply = create(client, auth)

    assert reply.status_code == 409 and reply.json()["error"]["code"] == "too_many_applications"
    assert create(client, auth, owner="owner-2").status_code == 201


def test_the_dashboard_counts_from_the_history(client, auth):
    create(client, auth, company="Untouched")  # to apply
    a = create(client, auth, company="A", status="sent", appliedOn="2026-12-01").json()["id"]
    change(client, auth, a, status="interview")
    change(client, auth, a, status="rejected")  # rejected after an interview: the interview still counts
    b = create(client, auth, company="B").json()["id"]
    change(client, auth, b, status="sent")
    change(client, auth, b, status="offer", nextAction="Answer", nextActionOn="2026-12-18")
    create(client, auth, company="C", status="rejected", nextAction="Nothing", nextActionOn="2026-12-16")
    create(client, auth, company="D", status="abandoned")
    create(client, auth, company="E", status="followed_up", appliedOn="2026-12-08", nextAction="Call",
           nextActionOn="2026-12-10")

    stats = client.get("/api/applications/stats", headers=auth()).json()

    assert stats["total"] == 6
    assert stats["byStatus"] == {"to_apply": 1, "sent": 0, "followed_up": 1, "interview": 0, "offer": 1,
                                 "rejected": 2, "abandoned": 1}
    assert stats["funnel"] == {"applied": 4, "interview": 2, "offer": 1}
    weeks = {item["weekStart"]: item["applied"] for item in stats["weekly"]}
    assert len(weeks) == 12 and max(weeks) == "2026-12-14"
    # A on the 1st (week of 30 Nov), E on the 8th (week of 7 Dec), B today (week of 14 Dec); C applied today too
    assert (weeks["2026-11-30"], weeks["2026-12-07"], weeks["2026-12-14"]) == (1, 1, 2)
    assert [item["company"] for item in stats["upcoming"]] == ["E", "B"]  # closed ones leave the list
    assert stats["averageMatch"] is None


def test_the_average_of_the_comparisons(client, auth, files):
    _, match = a_match(client, auth, files)
    create(client, auth, matchId=match["id"])
    create(client, auth)

    stats = client.get("/api/applications/stats", headers=auth()).json()

    assert stats["averageMatch"] == match["score"]


def test_only_deleting_everything_removes_them(client, auth):
    create(client, auth)

    client.delete("/api/me/data", headers=auth())
    assert len(listed(client, auth)) == 1
    assert client.get("/api/me", headers=auth()).json()["durable"]["applications"] == 1

    reply = client.delete("/api/me/all", headers=auth())
    assert reply.json()["deleted"]["applications"] == 1 and listed(client, auth) == []


def test_they_are_in_the_download_of_the_data(client, auth):
    identifier = create(client, auth, notes="important").json()["id"]

    data = client.get("/api/me/export", headers=auth()).json()

    assert [item["id"] for item in data["applications"]] == [identifier]
    assert data["applications"][0]["notes"] == "important" and data["applications"][0]["events"]
