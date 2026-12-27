"""StockSmith Dev holds a copy of real data, so it must not be able to act on anything real."""

import sqlite3

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

import app.models  # noqa: F401 — registers every model on Base.metadata
from app import bootstrap, deps, edition
from app.config import settings
from app.main import app
from app.models.base import Base
from app.security import hash_password
from app.services import (
    backup_scheduler,
    isolation,
    listing_reconcile,
    notification_scheduler,
    sync_scheduler,
)

HOST = ("127.0.0.1", 50000)


@pytest.fixture
def dev(monkeypatch):
    monkeypatch.setenv(edition.EDITION_ENV, "dev")


@pytest.fixture
def signed_in(monkeypatch):
    monkeypatch.setattr(settings, "shared_password_hash", hash_password("pw"))
    deps.reset_auth_cache()
    yield {"Authorization": "Bearer pw"}
    deps.reset_auth_cache()


def test_dev_keeps_its_own_data_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv(edition.EDITION_ENV, raising=False)
    assert bootstrap.data_dir() == tmp_path / "StockSmith"
    monkeypatch.setenv(edition.EDITION_ENV, "dev")
    assert bootstrap.data_dir() == tmp_path / "StockSmith-Dev"


def _insert(connection: sqlite3.Connection, table: str, **values) -> None:
    """Fills every other required column with a throwaway value."""
    for _, name, kind, not_null, default, is_key in connection.execute(f"PRAGMA table_info({table})"):
        if name not in values and not_null and default is None and not is_key:
            values[name] = 1 if any(t in kind.upper() for t in ("INT", "BOOL", "NUM")) else "2026-01-01"
    columns = ", ".join(values)
    marks = ", ".join("?" for _ in values)
    connection.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", list(values.values()))


def test_scrub_removes_everything_that_reaches_outside(tmp_path):
    db_path = tmp_path / "copy.db"
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(engine)
    engine.dispose()
    with sqlite3.connect(db_path) as connection:
        _insert(connection, "platform_connections", platform="etsy", refresh_token="secret", auto_sync_enabled=1)
        _insert(connection, "platform_app_credentials", platform="etsy", client_secret="secret")
        _insert(connection, "notification_settings", id=1, pushover_enabled=1, pushover_user_key="key")
        _insert(connection, "backup_settings", id=1, scheduled_enabled=1, secondary_dir="C:/OneDrive")

    isolation.scrub_database(db_path)

    with sqlite3.connect(db_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM platform_connections").fetchone() == (0,)
        assert connection.execute("SELECT COUNT(*) FROM platform_app_credentials").fetchone() == (0,)
        assert connection.execute(
            "SELECT pushover_enabled, pushover_user_key FROM notification_settings"
        ).fetchone() == (0, None)
        assert connection.execute("SELECT scheduled_enabled, secondary_dir FROM backup_settings").fetchone() == (0, None)


def test_scrub_fails_loudly_rather_than_leaving_a_copy_connected(tmp_path):
    with pytest.raises(sqlite3.OperationalError):
        isolation.scrub_database(tmp_path / "not-a-stocksmith.db")


@pytest.mark.parametrize(
    "host",
    ["api.etsy.com", "openapi.etsy.com", "api.ebay.com", "api.sandbox.ebay.com", "connect.squareup.com",
     "connect.squareupsandbox.com", "api.pushover.net", "ETSY.COM."],
)
def test_marketplaces_and_pushover_are_blocked(host):
    assert isolation.is_blocked(host)


def test_other_hosts_are_not_blocked():
    assert not isolation.is_blocked("127.0.0.1")
    assert not isolation.is_blocked("notebay.com")


@pytest.mark.anyio
async def test_a_blocked_request_never_leaves(monkeypatch):
    monkeypatch.setattr(isolation, "_installed", False)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", httpx.AsyncHTTPTransport.handle_async_request)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", httpx.HTTPTransport.handle_request)
    isolation.block_outbound_hosts()
    async with httpx.AsyncClient() as client:
        with pytest.raises(isolation.BlockedInDevEdition):
            await client.get("https://api.etsy.com/v3/application/openapi-ping")
    with httpx.Client() as client, pytest.raises(isolation.BlockedInDevEdition):
        client.get("https://api.ebay.com/")


def test_stores_cannot_be_connected_or_synced(dev, signed_in):
    client = TestClient(app, client=HOST)
    for path in ("/api/v1/platforms/etsy/connect", "/api/v1/platforms/square/connect"):
        response = client.post(path, json={}, headers=signed_in)
        assert response.status_code == 409
        assert "StockSmith Dev" in response.json()["detail"]
    assert client.patch("/api/v1/platforms/etsy/credentials", json={}, headers=signed_in).status_code == 409


def test_nothing_runs_in_the_background(dev):
    # Outside an event loop, so any start() that did create a task would raise.
    sync_scheduler.start()
    backup_scheduler.start()
    listing_reconcile.start()
    notification_scheduler.start()


def test_restore_from_a_file_refuses_anything_but_a_zip_on_this_computer(signed_in, tmp_path):
    notes = tmp_path / "notes.txt"
    notes.write_text("hello", encoding="utf-8")
    client = TestClient(app, client=HOST)
    for path in (notes, tmp_path / "missing.zip"):
        response = client.post("/api/v1/restore/stage-path", json={"path": str(path)}, headers=signed_in)
        assert response.status_code == 404
    phone = TestClient(app, client=("192.168.1.50", 50000))
    assert phone.post("/api/v1/restore/stage-path", json={"path": "x.zip"}, headers=signed_in).status_code == 403
