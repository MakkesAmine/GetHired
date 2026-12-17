"""Cover letters: written from a CV and an offer, kept until removed, downloaded with the profile."""

import io
import json

import pytest

from core.llm import LlmQuota
from tests.conftest import CV_LINES, EMAIL, Files

OFFER = "Société Nova recherche un data analyst. Python, SQL et Docker. Contact : rh@example.com"
PROFILE = {"fullName": "Camille Exemple", "email": "camille@example.com", "phone": "20 000 000",
           "city": "Tunis", "links": ["https://github.com/camille-exemple"]}
REPLY = {"paragraphs": [{"sentences": [{"text": "Your offer caught my attention.", "lines": []}]},
                        {"sentences": [{"text": "I built 12 dashboards with Python and SQL.", "lines": [1]}]}]}


class Writer:
    model = "fake/writer"

    def __init__(self, reply=REPLY, error=None):
        self.reply, self.error, self.asked = reply, error, []

    def __call__(self, prompt, schema=None):
        self.asked.append(prompt)
        if self.error:
            raise self.error
        return json.dumps(self.reply)


@pytest.fixture
def app(make_client, auth, upload):
    def make(writer=None, **settings):
        client = make_client(writer=writer or Writer(), **settings)
        cv = upload(the_client=client).json()["id"]
        offer = client.post("/api/offers", headers=auth(), json={"text": OFFER}).json()["id"]
        body = {"cvId": cv, "offerId": offer, "company": "Société Nova", "title": "Data analyst",
                "language": "en", "tone": "formal"}
        return client, body

    return make


def test_a_letter_is_written_from_the_cv_and_the_offer(app, auth):
    client, body = app()

    reply = client.post("/api/letters", headers=auth(), json=body)

    assert reply.status_code == 201
    letter = reply.json()
    assert letter["body"].startswith("Dear Hiring Manager,") and "12 dashboards" in letter["body"]
    assert letter["checks"] == [] and letter["removed"] == 0 and letter["company"] == "Société Nova"
    assert client.get(f"/api/letters/{letter['id']}", headers=auth()).json() == letter
    listed = client.get("/api/letters", headers=auth()).json()["items"]
    assert [item["id"] for item in listed] == [letter["id"]]


def test_a_failure_of_the_model_is_written_in_the_log_without_any_text(app, auth, caplog):
    error = RuntimeError('HTTP 400 json_validate_failed: {"failed_generation":"12 dashboards"}')
    client, body = app(Writer(error=error))

    reply = client.post("/api/letters", headers=auth(), json=body)

    assert reply.json()["error"]["code"] == "model_failed"
    assert "letter" in caplog.text and "HTTP 400 json_validate_failed" in caplog.text
    assert "12 dashboards" not in caplog.text and "Nova" not in caplog.text


def test_nothing_that_identifies_anyone_reaches_the_model(app, auth):
    writer = Writer()
    client, body = app(writer)
    client.put("/api/profile", headers=auth(), json=PROFILE)

    client.post("/api/letters", headers=auth(), json=body)

    for secret in (EMAIL, "Camille", "camille@example.com", "20 000 000", "github.com", "rh@example.com"):
        assert secret not in writer.asked[0]


def test_it_is_for_accounts_with_their_own_cv_and_offer(app, auth):
    client, body = app()

    assert client.post("/api/letters", headers=auth(kind="guest"), json=body).status_code == 403
    assert client.post("/api/letters", headers=auth("owner-2"), json=body).json()["error"]["code"] == "cv_not_found"
    missing = {**body, "offerId": "0192f0c4-0000-7000-8000-000000000000"}
    assert client.post("/api/letters", headers=auth(), json=missing).json()["error"]["code"] == "offer_not_found"


@pytest.mark.parametrize("change", [{"company": ""}, {"title": "x" * 201}, {"language": "de"}, {"tone": "rude"}])
def test_what_does_not_fit_is_refused(app, auth, change):
    client, body = app()

    assert client.post("/api/letters", headers=auth(), json={**body, **change}).status_code == 422


def test_the_day_has_a_number_of_letters_and_a_failure_is_not_charged(app, auth):
    client, body = app(Writer(error=LlmQuota("429")), writing_letters_per_person=1)
    assert client.post("/api/letters", headers=auth(), json=body).json()["error"]["code"] == "writing_quota"
    assert client.services.usage.of_owner("owner-1") == []

    client.services.writer = Writer()
    assert client.post("/api/letters", headers=auth(), json=body).status_code == 201
    assert client.post("/api/letters", headers=auth(), json=body).json()["error"]["code"] == "daily_limit"


def test_the_text_can_be_corrected_and_removed_by_its_owner_only(app, auth):
    client, body = app()
    letter = client.post("/api/letters", headers=auth(), json=body).json()
    address = f"/api/letters/{letter['id']}"

    assert client.patch(address, headers=auth("owner-2"), json={"body": "x"}).status_code == 404
    changed = client.patch(address, headers=auth(), json={"body": "My own words.\n\nThanks."})
    assert changed.json()["body"] == "My own words.\n\nThanks."
    assert client.patch(address, headers=auth(), json={"body": None}).status_code == 422
    assert client.delete(address, headers=auth("owner-2")).status_code == 404
    assert client.delete(address, headers=auth()).status_code == 204
    assert client.get(address, headers=auth()).status_code == 404


def test_the_employer_and_the_job_title_are_one_line_each(app, auth):
    client, body = app()

    letter = client.post("/api/letters", headers=auth(), json={**body, "company": "Nova\nSARL", "title": "Data\t analyst"}).json()

    assert (letter["company"], letter["title"]) == ("Nova SARL", "Data analyst")


def test_there_is_a_most_of_letters(app, auth):
    client, body = app(writing_letters_per_person=5)
    client.services.letters.cap = 1
    client.post("/api/letters", headers=auth(), json=body)

    assert client.post("/api/letters", headers=auth(), json=body).json()["error"]["code"] == "too_many_letters"


def test_the_downloads_carry_the_contact_details_of_the_profile(app, auth):
    import pdfplumber
    from docx import Document

    client, body = app()
    client.put("/api/profile", headers=auth(), json=PROFILE)
    letter = client.post("/api/letters", headers=auth(), json=body).json()

    pdf = client.get(f"/api/letters/{letter['id']}/pdf", headers=auth())
    word = client.get(f"/api/letters/{letter['id']}/docx", headers=auth())

    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.headers["content-disposition"] == 'attachment; filename="gethired-letter.pdf"'
    with pdfplumber.open(io.BytesIO(pdf.content)) as opened:
        text = "\n".join(page.extract_text() for page in opened.pages)
    for expected in ("Camille Exemple", "camille@example.com", "Tunis", "Société Nova", "12 dashboards"):
        assert expected in text
    document = "\n".join(p.text for p in Document(io.BytesIO(word.content)).paragraphs)
    assert "Camille Exemple" in document and "12 dashboards" in document
    assert client.get(f"/api/letters/{letter['id']}/pdf", headers=auth("owner-2")).status_code == 404


def test_the_letters_are_in_the_download_and_go_with_the_account_not_with_the_analyses(app, auth):
    client, body = app()
    client.post("/api/letters", headers=auth(), json=body)

    client.delete("/api/me/data", headers=auth())
    assert len(client.get("/api/me/export", headers=auth()).json()["letters"]) == 1
    assert client.get("/api/me", headers=auth()).json()["durable"]["letters"] == 1

    client.delete("/api/me/all", headers=auth())
    assert client.get("/api/letters", headers=auth()).json()["items"] == []


def test_lines_of_the_cv_are_the_ones_the_model_may_cite(app, auth):
    writer = Writer()
    client, body = app(writer)

    client.post("/api/letters", headers=auth(), json=body)

    assert "1. Built 12 dashboards with Python and SQL" in writer.asked[0]
    assert CV_LINES[0] not in writer.asked[0]
    assert Files.docx()  # the sample used everywhere
