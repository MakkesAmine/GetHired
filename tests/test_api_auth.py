"""Who is calling: a token signed by the interface, or nothing. Every refusal is the same 401."""

from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from api.auth import Owner, current_owner
from api.errors import install_errors
from api.middleware import install_middleware


@pytest.fixture
def client(verifier):
    app = FastAPI()
    install_middleware(app)
    install_errors(app)
    app.state.verifier = verifier

    @app.get("/private")
    def private(owner: Annotated[Owner, Depends(current_owner)]):
        return {"id": owner.id, "kind": owner.kind, "ip": owner.ip}

    @app.get("/public")
    def public():
        return {"ok": True}

    return TestClient(app)


def call(client, token=None, scheme="Bearer"):
    headers = {"Authorization": f"{scheme} {token}"} if token is not None else {}
    return client.get("/private", headers=headers)


def test_a_signed_token_names_the_owner(client, make_token):
    reply = call(client, make_token(sub="user-7", kind="user"))

    assert reply.status_code == 200 and reply.json() == {"id": "user-7", "kind": "user", "ip": None}


def test_a_token_without_a_kind_is_a_guest_who_is_kept_less_long(client, make_token):
    assert call(client, make_token(kind=None)).json()["kind"] == "guest"


def test_the_public_address_needs_no_token(client):
    assert client.get("/public").status_code == 200


@pytest.mark.parametrize("header", [None, "", "Bearer", "Bearer ", "Basic abc", "Token abc"])
def test_without_a_bearer_token_the_answer_is_401_and_says_how_to_authenticate(client, header):
    headers = {} if header is None else {"Authorization": header}

    reply = client.get("/private", headers=headers)

    assert reply.status_code == 401
    assert reply.json()["error"]["code"] == "authentication_required"
    assert reply.headers["www-authenticate"] == "Bearer"


def test_an_expired_token_is_told_apart_so_the_interface_can_ask_for_another(client, make_token):
    reply = call(client, make_token(lifetime=-60))

    assert (reply.status_code, reply.json()["error"]["code"]) == (401, "token_expired")


def refuses(client, token):
    reply = call(client, token)
    assert (reply.status_code, reply.json()["error"]["code"]) == (401, "invalid_token")


def test_a_token_signed_with_another_secret_is_refused(client, make_token):
    refuses(client, make_token(secret="another-secret-that-is-long-enough-1234"))


def test_an_unsigned_token_is_refused(client, make_token):
    refuses(client, make_token(algorithm="none", secret=None))


@pytest.mark.filterwarnings("ignore:The HMAC key")
def test_another_signing_algorithm_is_refused_even_with_the_same_secret(client, make_token):
    refuses(client, make_token(algorithm="HS512"))


@pytest.mark.parametrize("claims", [{"aud": "someone-else"}, {"iss": "someone-else"}])
def test_a_token_made_for_another_audience_or_by_another_issuer_is_refused(client, make_token, claims):
    refuses(client, make_token(**claims))


@pytest.mark.parametrize("missing", ["sub", "exp", "iat", "iss", "aud"])
def test_a_token_missing_a_claim_is_refused(client, make_token, missing):
    refuses(client, make_token(**{missing: None}))


def test_a_token_that_lives_longer_than_a_few_minutes_is_refused(client, make_token):
    refuses(client, make_token(lifetime=3600))


@pytest.mark.parametrize("sub", ["", "x" * 129, 42])
def test_an_owner_must_be_a_text_of_a_reasonable_size(client, make_token, sub):
    refuses(client, make_token(sub=sub))


def test_a_kind_that_does_not_exist_is_refused(client, make_token):
    refuses(client, make_token(kind="admin"))


def test_garbage_is_refused_without_an_error_of_ours(client):
    refuses(client, "not.a.token")
    refuses(client, "x" * 5000)


def test_the_address_of_the_visitor_is_taken_from_the_token_when_there_is_one(client, make_token):
    reply = client.get("/private", headers={"Authorization": f"Bearer {make_token(ip='203.0.113.7')}"})

    assert reply.json()["ip"] == "203.0.113.7"
    assert client.get("/private", headers={"Authorization": f"Bearer {make_token()}"}).json()["ip"] is None


@pytest.mark.parametrize("ip", ["", "x" * 65, 42])
def test_an_address_that_is_not_a_short_text_is_refused(client, make_token, ip):
    refuses(client, make_token(ip=ip))
