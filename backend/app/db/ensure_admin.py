"""Idempotent administrator account provisioning from environment variables.

Never commits or logs credentials. Accepts either a pre-hashed bcrypt
``ADMIN_PASSWORD_HASH`` (preferred for CI/CD) or ``ADMIN_PASSWORD`` for local
CLI usage. If ``ADMIN_EMAIL`` is not set, exits cleanly as a no-op.
"""

from __future__ import annotations

import os
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.entities import User, UserRole


def _resolve_password_hash(password: str | None, password_hash: str | None) -> str | None:
    cleaned_hash = (password_hash or "").strip()
    if cleaned_hash:
        if not cleaned_hash.startswith(("$2a$", "$2b$", "$2y$")):
            raise ValueError("ADMIN_PASSWORD_HASH must be a valid bcrypt hash.")
        return cleaned_hash
    cleaned_password = (password or "").strip()
    if not cleaned_password:
        return None
    if len(cleaned_password) < 8:
        raise ValueError("ADMIN_PASSWORD must be at least 8 characters long.")
    return hash_password(cleaned_password)


def ensure_admin_user(
    db: Session,
    *,
    email: str | None,
    full_name: str | None = None,
    password: str | None = None,
    password_hash: str | None = None,
) -> str:
    """Create or update an admin account. Returns 'skipped', 'created', or 'updated'."""
    normalized_email = (email or "").strip().lower()
    if not normalized_email:
        return "skipped"

    resolved_hash = _resolve_password_hash(password, password_hash)
    cleaned_name = (full_name or "").strip() or "TreeLife Administrator"

    existing = db.scalar(select(User).where(User.email == normalized_email))
    if existing is None:
        if resolved_hash is None:
            raise ValueError(
                "ADMIN_PASSWORD or ADMIN_PASSWORD_HASH is required to create a new admin account."
            )
        db.add(
            User(
                email=normalized_email,
                full_name=cleaned_name,
                password_hash=resolved_hash,
                role=UserRole.admin.value,
                is_active=True,
            )
        )
        db.commit()
        return "created"

    changed = False
    if existing.role != UserRole.admin.value:
        existing.role = UserRole.admin.value
        changed = True
    if not existing.is_active:
        existing.is_active = True
        changed = True
    if full_name and full_name.strip() and existing.full_name != full_name.strip():
        existing.full_name = full_name.strip()
        changed = True
    if resolved_hash is not None:
        existing.password_hash = resolved_hash
        changed = True
    if changed:
        db.commit()
        return "updated"
    return "unchanged"


def main() -> int:
    email = os.environ.get("ADMIN_EMAIL")
    full_name = os.environ.get("ADMIN_FULL_NAME")
    password = os.environ.get("ADMIN_PASSWORD")
    password_hash = os.environ.get("ADMIN_PASSWORD_HASH")
    with SessionLocal() as db:
        outcome = ensure_admin_user(
            db,
            email=email,
            full_name=full_name,
            password=password,
            password_hash=password_hash,
        )
    if outcome == "skipped":
        print("ADMIN_EMAIL is not set; skipping admin provisioning.")
    else:
        print(f"Admin account status for {(email or '').strip().lower()}: {outcome}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
