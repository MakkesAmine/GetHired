"""The contact details of an account: kept until the person removes them, never needed by a guest, and
added to documents after a model has written them (never sent to one)."""

import pytest

FULL = {
    "fullName": "Camille Exemple",
    "email": "camille@example.com",
    "phone": "20 000 000",
    "city": "Tunis",
    "links": ["https://github.com/camille-exemple"],
}
EMPTY = {"fullName": "", "email": "", "phone": "", "city": "", "links": []}


def profile_of(client, auth, owner="owner-1"):
    return client.get("/api/profile", headers=auth(owner)).json()


def test_an_account_that_saved_nothing_has_an_empty_profile(client, auth):
    reply = client.get("/api/profile", headers=auth("owner-1"))

    assert reply.status_code == 200 and reply.json() == EMPTY


def test_what_is_saved_comes_back_without_the_spaces_around(client, auth):
    sent = {**FULL, "fullName": "  Camille Exemple  ", "links": [" https://github.com/camille-exemple ", ""]}

    saved = client.put("/api/profile", headers=auth(), json=sent)

    assert saved.status_code == 200 and saved.json() == FULL
    assert profile_of(client, auth) == FULL


def test_saving_again_replaces_everything(client, auth):
    client.put("/api/profile", headers=auth(), json=FULL)

    client.put("/api/profile", headers=auth(), json={**EMPTY, "city": "Sfax"})

    assert profile_of(client, auth) == {**EMPTY, "city": "Sfax"}


def test_nobody_else_sees_it(client, auth):
    client.put("/api/profile", headers=auth("owner-1"), json=FULL)

    assert profile_of(client, auth, "owner-2") == EMPTY


@pytest.mark.parametrize(
    "change",
    [
        {"fullName": "x" * 201},
        {"email": "not an address"},
        {"phone": "1" * 41},
        {"city": "x" * 121},
        {"links": ["https://example.com/a"] * 7},
        {"links": ["javascript:alert(1)"]},
        {"links": ["ftp://example.com"]},
        {"links": ["https://example.com/" + "x" * 300]},
        {"owner": "owner-2"},  # a field nobody asked for
    ],
)
def test_what_does_not_fit_is_refused(client, auth, change):
    reply = client.put("/api/profile", headers=auth(), json={**FULL, **change})

    assert reply.status_code == 422 and reply.json()["error"]["code"] == "validation_error"
    assert profile_of(client, auth) == EMPTY


def test_a_guest_has_no_profile(client, auth):
    for reply in (
        client.get("/api/profile", headers=auth("visitor", "guest")),
        client.put("/api/profile", headers=auth("visitor", "guest"), json=FULL),
    ):
        assert reply.status_code == 403 and reply.json()["error"]["code"] == "account_required"


def test_erasing_the_analyses_keeps_the_profile(client, auth, upload):
    upload()
    client.put("/api/profile", headers=auth(), json=FULL)

    client.delete("/api/me/data", headers=auth())

    assert profile_of(client, auth) == FULL


def test_erasing_everything_removes_the_profile_and_the_analyses(client, auth, upload):
    cv = upload().json()["id"]
    client.put("/api/profile", headers=auth(), json=FULL)

    reply = client.delete("/api/me/all", headers=auth())

    assert reply.status_code == 200
    assert reply.json()["deleted"]["cvs"] == 1 and reply.json()["deleted"]["profiles"] == 1
    assert profile_of(client, auth) == EMPTY
    assert client.get(f"/api/cv/{cv}", headers=auth()).status_code == 404


def test_erasing_everything_leaves_the_others_alone(client, auth):
    client.put("/api/profile", headers=auth("owner-2"), json=FULL)

    client.delete("/api/me/all", headers=auth("owner-1"))

    assert profile_of(client, auth, "owner-2") == FULL


def test_who_am_i_counts_the_profile(client, auth):
    assert client.get("/api/me", headers=auth()).json()["durable"] == {"applications": 0, "profiles": 0, "letters": 0, "resumes": 0}

    client.put("/api/profile", headers=auth(), json=FULL)

    assert client.get("/api/me", headers=auth()).json()["durable"] == {"applications": 0, "profiles": 1, "letters": 0, "resumes": 0}


def test_saving_an_empty_profile_removes_it(client, auth):
    # Emptying the fields is how a person removes their contact details: no row is left behind.
    client.put("/api/profile", headers=auth(), json=FULL)

    client.put("/api/profile", headers=auth(), json=EMPTY)

    assert client.get("/api/me", headers=auth()).json()["durable"]["profiles"] == 0
    assert profile_of(client, auth) == EMPTY
