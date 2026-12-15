"""Comparing a CV and an offer: the score of the written rules, line by line."""

import pytest

OFFER = """Data analyst wanted.
We need Python, SQL and Docker.
3 years of experience required.
Engineering degree.
"""


@pytest.fixture
def both(client, upload, auth):
    cv = upload().json()
    offer = client.post("/api/offers", headers=auth(), json={"text": OFFER}).json()
    return cv["id"], offer["id"]


def compare(client, auth, cv, offer, owner="owner-1", language="en"):
    return client.post("/api/matches", headers=auth(owner),
                       json={"cvId": cv, "offerId": offer, "language": language})


def test_a_match_gives_the_score_and_the_points_of_each_line(client, auth, both):
    reply = compare(client, auth, *both)

    assert reply.status_code == 201
    body = reply.json()
    assert reply.headers["location"] == f"/api/matches/{body['id']}"
    assert (body["cvId"], body["offerId"]) == both
    earned = [line["earned"] for line in body["signals"] if line["earned"] is not None]
    assert body["score"] == sum(earned) and 0 < body["score"] <= 100
    skills = next(line for line in body["signals"] if line["name"] == "required_skills")
    assert skills["detail"] == "3 of 3" and skills["missing"] == []
    assert body["modelRank"] is None and body["note"]


def test_what_the_cv_does_not_show_is_named(client, auth, upload, files):
    lean = upload(files.docx(["Experience", "Data analyst, 2023 - 2024", "Built things with Python"])).json()
    offer = client.post("/api/offers", headers=auth(), json={"text": OFFER}).json()

    body = compare(client, auth, lean["id"], offer["id"]).json()

    skills = next(line for line in body["signals"] if line["name"] == "required_skills")
    assert skills["missing"] == ["SQL", "Docker"]


def test_the_words_follow_the_language(client, auth, both):
    english = compare(client, auth, *both, language="en").json()
    french = compare(client, auth, *both, language="fr").json()

    assert english["score"] == french["score"] and english["note"] != french["note"]


def test_the_rank_of_the_trained_model_is_shown_beside_the_score_when_there_is_one(
    make_client, auth, upload, files
):
    class Ranking:
        def score(self, signals):
            return 50.0

    client = make_client(match_model=Ranking())
    cv = upload(the_client=client).json()
    offer = client.post("/api/offers", headers=auth(), json={"text": OFFER}).json()

    body = compare(client, auth, cv["id"], offer["id"]).json()

    assert body["modelRank"] == 50.0 and body["score"] != 50


def test_the_match_can_be_read_again(client, auth, both):
    sent = compare(client, auth, *both).json()

    again = client.get(f"/api/matches/{sent['id']}", headers=auth())

    assert again.status_code == 200 and again.json() == sent


def test_a_cv_or_an_offer_that_is_not_there_is_not_found_and_says_which(client, auth, both):
    nobody = "00000000-0000-7000-8000-000000000000"

    no_cv = compare(client, auth, nobody, both[1])
    no_offer = compare(client, auth, both[0], nobody)

    assert (no_cv.status_code, no_cv.json()["error"]["code"]) == (404, "cv_not_found")
    assert (no_offer.status_code, no_offer.json()["error"]["code"]) == (404, "offer_not_found")


def test_nobody_can_match_the_cv_or_the_offer_of_someone_else(client, auth, both):
    stolen = compare(client, auth, *both, owner="owner-2")

    assert (stolen.status_code, stolen.json()["error"]["code"]) == (404, "cv_not_found")


def test_nobody_can_read_the_match_of_someone_else(client, auth, both):
    sent = compare(client, auth, *both).json()

    other = client.get(f"/api/matches/{sent['id']}", headers=auth("owner-2"))

    assert (other.status_code, other.json()["error"]["code"]) == (404, "match_not_found")


@pytest.mark.parametrize(
    "body",
    [
        {"cvId": "not-an-id", "offerId": "00000000-0000-7000-8000-000000000000"},
        {"cvId": "00000000-0000-7000-8000-000000000000"},
        {"cvId": "00000000-0000-7000-8000-000000000000", "offerId": "00000000-0000-7000-8000-000000000000",
         "language": "de"},
    ],
)
def test_a_body_that_makes_no_sense_is_a_validation_error(client, auth, body):
    reply = client.post("/api/matches", headers=auth(), json=body)

    assert reply.status_code == 422 and reply.json()["error"]["code"] == "validation_error"


def test_a_match_needs_a_token(client, both):
    reply = client.post("/api/matches", json={"cvId": both[0], "offerId": both[1]})

    assert reply.status_code == 401
