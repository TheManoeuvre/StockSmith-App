"""Network access: who can reach what once the backend listens beyond loopback."""

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import bootstrap, deps
from app.config import settings
from app.main import app
from app.security import hash_password
from app.services import network_access
from app.web import mount_web_ui

HOST = ("127.0.0.1", 50000)
PHONE = ("192.168.1.50", 50000)


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(bootstrap, "data_dir", lambda: tmp_path)
    monkeypatch.setenv(network_access.ACTIVE_ENV, "off")
    monkeypatch.setattr(settings, "shared_password_hash", hash_password("old"))
    (tmp_path / "config.json").write_text(
        json.dumps({"shared_password": "old", "bootstrap_info_consumed": False}), encoding="utf-8"
    )
    deps.reset_auth_cache()
    yield tmp_path
    deps.reset_auth_cache()


def _auth(password: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {password}"}


def test_off_by_default_and_binds_loopback():
    assert network_access.is_enabled() is False
    assert network_access.bind_host() == "127.0.0.1"


def test_enabling_binds_all_interfaces_at_the_next_start():
    client = TestClient(app, client=HOST)
    body = client.put("/api/v1/network-access", json={"enabled": True}, headers=_auth("old")).json()
    assert (body["enabled"], body["active"]) == (True, False)
    assert network_access.bind_host() == "0.0.0.0"
    assert network_access.is_active()


def test_a_corrupt_marker_counts_as_off(data_dir):
    (data_dir / network_access.MARKER).write_text("[", encoding="utf-8")
    assert network_access.bind_host() == "127.0.0.1"


def test_another_device_cannot_collect_the_password(data_dir):
    assert TestClient(app, client=PHONE).get("/bootstrap-info").status_code == 403
    # ...and its attempt does not use up the desktop app's one go.
    assert TestClient(app, client=HOST).get("/bootstrap-info").json()["sharedPassword"] == "old"


def test_another_device_cannot_change_network_access():
    client = TestClient(app, client=PHONE)
    assert client.get("/api/v1/network-access", headers=_auth("old")).status_code == 403
    assert client.post("/api/v1/network-access/reset-password", headers=_auth("old")).status_code == 403


def test_reset_password_signs_everyone_else_out(data_dir):
    client = TestClient(app, client=HOST)
    assert client.get("/api/v1/network-access", headers=_auth("old")).status_code == 200
    new = client.post("/api/v1/network-access/reset-password", headers=_auth("old")).json()["shared_password"]
    assert client.get("/api/v1/network-access", headers=_auth("old")).status_code == 401
    assert client.get("/api/v1/network-access", headers=_auth(new)).status_code == 200
    assert json.loads((data_dir / "config.json").read_text(encoding="utf-8"))["shared_password"] == new


def test_web_ui_serves_pages_and_files_but_not_outside_its_folder(tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<html>app</html>", encoding="utf-8")
    (web / "app.js").write_text("js", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    site = FastAPI()
    mount_web_ui(site, web)
    client = TestClient(site)

    assert client.get("/app.js").text == "js"
    assert client.get("/stock-takes/1").text == "<html>app</html>"
    assert client.get("/%2e%2e/secret.txt").text == "<html>app</html>"
    assert client.get("/api/v1/nope").status_code == 404


def test_marketplace_callback_does_not_run_script_from_its_link():
    page = TestClient(app, client=PHONE).get(
        "/api/v1/platforms/etsy/callback", params={"error": "<script>alert(1)</script>"}
    )
    assert "<script>" not in page.text
    assert "&lt;script&gt;" in page.text
