"""The CVs written in the app: saved with a version, scored, downloaded, filled from a file."""

import io
import json

import pytest

from core.llm import LlmQuota
from tests.conftest import CV_LINES, EMAIL, PHONE, Files

DATA = {"headline": "Data analyst", "experiences": [{"title": "Intern", "organisation": "Example", "start": "2025",
        "lines": ["Built 12 dashboards with Python and SQL", "reports for the team"]}],
        "skills": [{"name": "", "items": ["Python", "SQL"]}]}
BODY = {"name": "My CV", "language": "en", "country": "fr", "data": DATA}
REPLY = {"headline": "", "summary": "", "experiences": [{"title": "Data analyst", "organisation": "", "city": "",
         "start": "2023", "end": "2024", "lines": ["Built 12 dashboards with Python and SQL"]}], "education": [],
         "projects": [], "skills": [{"name": "", "items": ["Python"]}], "languages": [], "certifications": [],
         "interests": ""}
PROFILE = {"fullName": "Camille Exemple", "email": "camille@example.com", "phone": "20 000 000", "city": "Tunis",
           "links": []}


class Writer:
    model = "fake/writer"

    def __init__(self, reply=REPLY, error=None):
        self.reply, self.error, self.asked = reply, error, []

    def __call__(self, prompt, schema=None):
        self.asked.append(prompt)
        if self.error:
            raise self.error
        return json.dumps(self.reply)


def create(client, auth, owner="owner-1", **changes):
    return client.post("/api/resumes", headers=auth(owner), json={**BODY, **changes})


def test_a_resume_is_saved_and_listed(client, auth):
    reply = create(client, auth)

    assert reply.status_code == 201
    saved = reply.json()
    assert saved["name"] == "My CV" and saved["version"] == 1
    assert saved["data"]["experiences"][0]["lines"] == ["Built 12 dashboards with Python and SQL", "reports for the team"]
    assert saved["data"]["first"] == "experiences"
    assert client.get(f"/api/resumes/{saved['id']}", headers=auth()).json() == saved
    assert [r["id"] for r in client.get("/api/resumes", headers=auth()).json()["items"]] == [saved["id"]]


def test_it_is_for_accounts_and_their_own(client, auth):
    saved = create(client, auth).json()
    address = f"/api/resumes/{saved['id']}"

    assert client.post("/api/resumes", headers=auth(kind="guest"), json=BODY).status_code == 403
    assert client.get(address, headers=auth("owner-2")).status_code == 404
    assert client.delete(address, headers=auth("owner-2")).status_code == 404
    assert client.get(address + "/pdf", headers=auth("owner-2")).status_code == 404
    put = client.put(address, headers=auth("owner-2"), json={**BODY, "version": 1})
    assert put.status_code == 404


def test_a_save_made_from_an_old_version_is_refused(client, auth):
    saved = create(client, auth).json()
    address = f"/api/resumes/{saved['id']}"

    first = client.put(address, headers=auth(), json={**BODY, "name": "Second", "version": 1})
    stale = client.put(address, headers=auth(), json={**BODY, "name": "Other tab", "version": 1})

    assert first.status_code == 200 and first.json()["version"] == 2
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "version_conflict"
    assert client.get(address, headers=auth()).json()["name"] == "Second"


@pytest.mark.parametrize(
    "changes",
    [{"name": ""}, {"language": "de"}, {"country": "de"}, {"data": {"unknown": 1}},
     {"data": {"headline": "x" * 201}}],
)
def test_what_does_not_fit_is_refused(client, auth, changes):
    assert create(client, auth, **changes).status_code == 422


def test_there_is_a_most_of_resumes(client, auth):
    client.services.resumes.cap = 1
    create(client, auth)

    assert create(client, auth).json()["error"]["code"] == "too_many_resumes"


def test_the_score_says_what_to_fix_line_by_line_without_saving(client, auth):
    client.put("/api/profile", headers=auth(), json=PROFILE)

    reply = client.post("/api/resumes/score", headers=auth(), json={"language": "en", "data": DATA})

    assert reply.status_code == 200
    body = reply.json()
    assert 0 < body["score"] <= 100 and body["categories"] and body["advice"]
    assert body["lines"] == [
        {"text": "Built 12 dashboards with Python and SQL", "problems": []},
        {"text": "reports for the team", "problems": ["no_action_verb", "no_figure"]},
    ]
    assert [block["kind"] for block in body["blocks"]][:3] == ["name", "headline", "contacts"]
    assert client.get("/api/resumes", headers=auth()).json()["items"] == []


@pytest.mark.parametrize("kind", ["pdf", "docx"])
def test_the_downloads_carry_the_profile_and_the_lines(client, auth, tmp_path, kind):
    from core.reading import read_document

    client.put("/api/profile", headers=auth(), json=PROFILE)
    saved = create(client, auth).json()

    reply = client.get(f"/api/resumes/{saved['id']}/{kind}", headers=auth())

    assert reply.headers["content-disposition"] == f'attachment; filename="gethired-cv.{kind}"'
    path = tmp_path / f"cv.{kind}"
    path.write_bytes(reply.content)
    text = read_document(path).text
    assert "Camille Exemple" in text and "Built 12 dashboards with Python and SQL" in text


def test_a_canadian_resume_is_on_letter_paper(client, auth):
    import pdfplumber

    saved = create(client, auth, country="ca").json()
    reply = client.get(f"/api/resumes/{saved['id']}/pdf", headers=auth())

    with pdfplumber.open(io.BytesIO(reply.content)) as opened:
        assert (round(opened.pages[0].width), round(opened.pages[0].height)) == (612, 792)


def test_a_draft_is_filled_from_an_analysed_cv(make_client, auth, upload):
    writer = Writer()
    client = make_client(writer=writer)
    cv = upload(the_client=client).json()["id"]

    reply = client.post("/api/resumes/from-cv", headers=auth(), json={"cvId": cv})

    assert reply.status_code == 200
    draft = reply.json()
    assert draft["data"]["experiences"][0]["lines"] == ["Built 12 dashboards with Python and SQL"]
    assert draft["checks"] == [] and draft["contacts"] == {"fullName": "", "email": "", "phone": "", "links": []}
    assert EMAIL not in writer.asked[0]
    assert client.get("/api/resumes", headers=auth()).json()["items"] == []  # nothing is saved yet


def test_a_draft_is_filled_from_a_file_with_the_contacts_read_apart(make_client, auth):
    writer = Writer()
    client = make_client(writer=writer)

    reply = client.post("/api/resumes/import", headers=auth(),
                        files={"file": ("cv.docx", Files.docx(CV_LINES))}, data={"language": "en"})

    assert reply.status_code == 200
    assert reply.json()["contacts"]["email"] == EMAIL and reply.json()["contacts"]["phone"] == PHONE
    assert reply.json()["contacts"]["fullName"] == "Camille Exemple"
    assert EMAIL not in writer.asked[0] and PHONE not in writer.asked[0]


def test_an_import_is_counted_and_a_failure_is_not_charged(make_client, auth, upload):
    client = make_client(writer=Writer(error=LlmQuota("429")), writing_imports_per_person=1)
    cv = upload(the_client=client).json()["id"]

    assert client.post("/api/resumes/from-cv", headers=auth(), json={"cvId": cv}).status_code == 503
    client.services.writer = Writer()
    assert client.post("/api/resumes/from-cv", headers=auth(), json={"cvId": cv}).status_code == 200
    second = client.post("/api/resumes/from-cv", headers=auth(), json={"cvId": cv})
    assert second.json()["error"]["code"] == "daily_limit"


def test_the_resumes_are_in_the_download_and_go_with_the_account(client, auth):
    create(client, auth)

    client.delete("/api/me/data", headers=auth())
    assert [r["name"] for r in client.get("/api/me/export", headers=auth()).json()["resumes"]] == ["My CV"]
    assert client.get("/api/me", headers=auth()).json()["durable"]["resumes"] == 1

    client.delete("/api/me/all", headers=auth())
    assert client.get("/api/resumes", headers=auth()).json()["items"] == []


OFFER = "Nova is looking for a data analyst with Python, SQL and Docker experience."


def test_changes_are_proposed_for_an_offer_and_nothing_is_saved(make_client, auth):
    writer = Writer({"summary": "Data analyst with Python and SQL.", "lines": []})
    client = make_client(writer=writer)

    reply = client.post("/api/resumes/adapt", headers=auth(), json={"language": "en", "data": DATA, "offerText": OFFER})

    assert reply.status_code == 200
    body = reply.json()
    assert [change["kind"] for change in body["changes"]] == ["summary"] and body["missing"] == ["Docker"]
    assert client.get("/api/resumes", headers=auth()).json()["items"] == []


def test_adapting_is_counted_two_a_day(make_client, auth):
    client = make_client(writer=Writer({"summary": "", "lines": []}))
    send = {"language": "en", "data": DATA, "offerText": OFFER}

    assert [client.post("/api/resumes/adapt", headers=auth(), json=send).status_code for _ in range(3)] == [200, 200, 429]


def test_the_match_with_an_offer_is_scored_without_a_model_call(make_client, auth):
    writer = Writer()
    client = make_client(writer=writer)

    reply = client.post("/api/resumes/match", headers=auth(), json={"language": "en", "data": DATA, "offerText": OFFER})

    assert reply.status_code == 200 and 0 <= reply.json()["score"] <= 100
    assert reply.json()["missing"] == ["Docker"] and writer.asked == []


@pytest.mark.parametrize("address", ["/api/resumes/adapt", "/api/resumes/match"])
def test_the_offer_tools_are_for_accounts(client, auth, address):
    reply = client.post(address, headers=auth(kind="guest"), json={"data": DATA, "offerText": OFFER})

    assert reply.status_code == 403
