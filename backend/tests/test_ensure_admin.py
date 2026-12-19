"""Tests for idempotent admin provisioning via environment variables / bcrypt hash."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.core.security import hash_password, verify_password
from app.db.ensure_admin import ensure_admin_user
from app.db.session import SessionLocal
from app.models.entities import User


def test_ensure_admin_skips_when_email_missing(client):
    with SessionLocal() as db:
        assert ensure_admin_user(db, email=None, password="secret-password-1") == "skipped"
        assert ensure_admin_user(db, email="   ", password="secret-password-1") == "skipped"


def test_ensure_admin_creates_and_authenticates_via_bcrypt_hash(client):
    pw_hash = hash_password("RealAdminPass!2026")
    with SessionLocal() as db:
        outcome = ensure_admin_user(
            db,
            email="Admin@Example.org",
            full_name="Government Oversight Admin",
            password_hash=pw_hash,
        )
        assert outcome == "created"
        row = db.scalar(select(User).where(User.email == "admin@example.org"))
        assert row is not None
        assert row.role == "admin"
        assert row.is_active is True
        assert row.full_name == "Government Oversight Admin"
        assert verify_password("RealAdminPass!2026", row.password_hash)

        # Re-running without a new password leaves the admin account intact
        assert ensure_admin_user(db, email="admin@example.org") == "unchanged"

    # Logging in via HTTP works and has admin privileges
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.org", "password": "RealAdminPass!2026"},
    )
    assert login.status_code == 200, login.text
    assert login.json()["role"] == "admin"
    token = login.json()["access_token"]
    audit = client.get("/api/v1/audit", headers={"Authorization": f"Bearer {token}"})
    assert audit.status_code == 200, audit.text


def test_ensure_admin_rejects_short_password_and_invalid_hash(client):
    with SessionLocal() as db:
        with pytest.raises(ValueError, match="at least 8 characters"):
            ensure_admin_user(db, email="admin@example.org", password="short")
        with pytest.raises(ValueError, match="valid bcrypt hash"):
            ensure_admin_user(db, email="admin@example.org", password_hash="not-a-hash")


def test_release_module_only_needs_database_settings():
    import subprocess
    import sys

    probe = subprocess.run(
        [
            sys.executable,
            "-c",
            "import app.db.release, sys; "
            "assert 'app.db.session' not in sys.modules; "
            "assert 'app.core.security' not in sys.modules",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert probe.returncode == 0, probe.stderr
