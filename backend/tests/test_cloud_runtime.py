"""Cloud runtime must never mutate schema or seed data on startup/request."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core.config import normalize_database_url
from app.db.session import get_db
from app.main import create_app


def test_liveness_does_not_need_database(monkeypatch):
    monkeypatch.setattr(
        "app.db.session.SessionLocal",
        lambda: (_ for _ in ()).throw(AssertionError("Liveness must not connect to the database")),
    )
    with TestClient(create_app()) as client:
        assert client.get("/healthz").json() == {"status": "ok"}


def test_request_dependency_only_opens_and_closes_session(monkeypatch):
    calls = []

    class Session:
        def close(self):
            calls.append("close")

    session = Session()
    monkeypatch.setattr("app.db.session.SessionLocal", lambda: session)
    dependency = get_db()
    assert next(dependency) is session
    dependency.close()
    assert calls == ["close"]


def test_cloud_sql_socket_url_does_not_force_tcp_ssl():
    url = "postgresql://runtime:password@/treelife?host=/cloudsql/project:region:instance"
    normalized = normalize_database_url(url)
    assert normalized.startswith("postgresql+psycopg://")
    assert "sslmode" not in normalized


def test_remote_tcp_database_still_requires_ssl():
    assert normalize_database_url("postgres://u:p@db.example.com/treelife").endswith(
        "?sslmode=require"
    )


def test_production_seed_refuses_even_when_demo_flag_enabled(monkeypatch):
    from app import seed

    monkeypatch.setattr(
        seed, "get_settings", lambda: SimpleNamespace(is_production=True, seed_demo_data=True)
    )
    with pytest.raises(SystemExit, match="Refusing to seed"):
        seed.seed()
