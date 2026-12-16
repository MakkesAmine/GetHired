"""The application as a whole: closed by default, honest about its health, and limited in what it
accepts at once."""

import threading
import time

import pytest

from api.app import ConfigurationError, create_app
from api.settings import Settings


def test_the_server_refuses_to_start_without_a_signing_secret(empty_engine):
    with pytest.raises(ConfigurationError, match="AUTH_SECRET"):
        create_app(Settings(_env_file=None), services=object())


def test_the_health_check_is_public_and_says_whether_the_database_answers(client):
    reply = client.get("/api/health")

    assert reply.status_code == 200
    assert reply.json() == {"status": "ok", "database": True, "cache": "memory"}


def test_the_documentation_pages_are_closed_unless_asked_for(client, make_client):
    assert [client.get(path).status_code for path in ("/docs", "/redoc", "/openapi.json")] == [404] * 3
    assert make_client(api_docs=True).get("/openapi.json").status_code == 200


def test_no_other_website_is_allowed_to_call_the_api_from_a_browser(client):
    reply = client.options(
        "/api/cv",
        headers={"Origin": "https://elsewhere.example.org", "Access-Control-Request-Method": "POST"},
    )

    assert "access-control-allow-origin" not in reply.headers


def test_every_private_address_asks_for_a_token(client):
    private = [("get", "/api/cv/x"), ("post", "/api/cv"), ("post", "/api/offers"),
               ("get", "/api/offers/x"), ("post", "/api/matches"), ("get", "/api/matches/x")]

    codes = [getattr(client, method)(path).status_code for method, path in private]

    assert codes == [401] * len(private)


def test_a_server_that_is_busy_says_so_instead_of_piling_up_work(
    make_client, fake_finder, files, auth
):
    busy = make_client(finder=fake_finder(delay=0.8), parallel=1, wait=0.1, timeout=5)
    send = {"headers": auth(), "files": {"file": ("cv.docx", files.docx())}, "data": {"language": "en"}}
    first = {}

    def slow():
        first["reply"] = busy.post("/api/cv", **send)

    worker = threading.Thread(target=slow)
    worker.start()
    time.sleep(0.3)
    second = busy.post("/api/cv", **send)
    worker.join()

    assert (second.status_code, second.json()["error"]["code"]) == (503, "busy")
    assert second.headers["retry-after"] and first["reply"].status_code == 201


def test_an_unexpected_failure_while_reading_is_a_generic_error_that_leaks_nothing(
    make_client, fake_finder, files, auth, tmp_path, monkeypatch
):
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    broken = make_client(finder=fake_finder(error=RuntimeError("the CV of Camille Exemple broke it")))

    reply = broken.post("/api/cv", headers=auth(), files={"file": ("cv.docx", files.docx())},
                        data={"language": "en"})

    assert (reply.status_code, reply.json()["error"]["code"]) == (500, "internal_error")
    assert "Camille" not in reply.text and list(tmp_path.iterdir()) == []
