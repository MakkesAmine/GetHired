"""Every error of the API has the same shape, says what the caller can act on, and nothing else."""

import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from api.errors import ApiError, install_errors
from api.middleware import install_middleware

SECRET_TEXT = "the private text of a CV, with a name and a phone number"


class Body(BaseModel):
    text: str = Field(min_length=10)


@pytest.fixture
def client():
    app = FastAPI()
    install_middleware(app)
    install_errors(app)

    @app.get("/fine")
    def fine():
        return {"ok": True}

    @app.get("/refused")
    def refused():
        raise ApiError(409, "already_there", "This is already there.", {"id": "abc"})

    @app.get("/broken")
    def broken():
        raise RuntimeError(f"database exploded while reading {SECRET_TEXT}")

    @app.post("/body")
    def body(item: Body):
        return item

    return TestClient(app, raise_server_exceptions=False)


def test_an_error_of_the_caller_has_a_stable_code_a_message_and_details(client):
    reply = client.get("/refused")

    assert reply.status_code == 409
    assert reply.json()["error"] == {
        "code": "already_there",
        "message": "This is already there.",
        "details": {"id": "abc"},
        "requestId": reply.headers["x-request-id"],
    }


def test_a_bad_body_says_which_field_is_wrong_and_never_repeats_what_was_sent(client):
    reply = client.post("/body", json={"text": "zebra-42", "extra": SECRET_TEXT})

    assert reply.status_code == 422
    error = reply.json()["error"]
    assert error["code"] == "validation_error"
    assert [d["field"] for d in error["details"]] == ["text"]
    assert "zebra-42" not in reply.text and SECRET_TEXT not in reply.text  # nothing is echoed


def test_a_missing_body_is_the_same_kind_of_error(client):
    reply = client.post("/body")

    assert reply.status_code == 422 and reply.json()["error"]["code"] == "validation_error"


def test_an_unknown_address_and_a_wrong_method_have_the_same_shape(client):
    unknown, wrong = client.get("/nowhere"), client.post("/fine")

    assert (unknown.status_code, unknown.json()["error"]["code"]) == (404, "not_found")
    assert (wrong.status_code, wrong.json()["error"]["code"]) == (405, "method_not_allowed")


def test_an_unexpected_error_is_generic_outside_and_detailed_in_the_log(client, caplog):
    with caplog.at_level(logging.ERROR, logger="api"):
        reply = client.get("/broken")

    assert reply.status_code == 500
    error = reply.json()["error"]
    assert error["code"] == "internal_error" and error["requestId"] == reply.headers["x-request-id"]
    assert "exploded" not in reply.text and SECRET_TEXT not in reply.text
    logged = " ".join(record.getMessage() for record in caplog.records)
    assert error["requestId"] in logged and "RuntimeError" in logged
    assert SECRET_TEXT not in logged  # the message of the exception can hold anything: not logged


def test_every_answer_is_private_and_not_guessed_as_another_type(client):
    for reply in (client.get("/fine"), client.get("/refused"), client.get("/broken")):
        assert reply.headers["cache-control"] == "no-store"
        assert reply.headers["x-content-type-options"] == "nosniff"
        assert reply.headers["x-request-id"]


def test_each_request_gets_its_own_number(client):
    assert client.get("/fine").headers["x-request-id"] != client.get("/fine").headers["x-request-id"]
