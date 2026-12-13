"""Optional profile photos for farmers and field officers."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.domain.errors import DomainError
from app.models.entities import User
from app.services import uploads
from app.services.common import utcnow

MAX_PHOTO_BYTES = 2 * 1024 * 1024
MEDIA_TYPES = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}


def detect_photo(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    return None


def _photo_key(user: User) -> str | None:
    if not user.profile_photo_ext:
        return None
    return user.profile_photo_key or f"profiles/{user.id}.{user.profile_photo_ext}"


def photo_bytes(user: User) -> bytes | None:
    key = _photo_key(user)
    return uploads.get_storage().read(key) if key else None


def save_profile_photo(db: Session, user: User, data: bytes) -> None:
    if not data:
        raise DomainError("Choose a photo to upload.", field="photo")
    if len(data) > MAX_PHOTO_BYTES:
        raise DomainError("Choose a photo smaller than 2 MB.", field="photo")
    extension = detect_photo(data)
    if extension is None:
        raise DomainError("Use a JPEG, PNG, or WebP photo.", field="photo")
    db.refresh(user, with_for_update=True)
    previous_key = _photo_key(user)
    key = uploads.object_key(f"profiles/{user.id}/{uuid.uuid4()}.{extension}")
    user.profile_photo_key = key
    user.profile_photo_ext = extension
    user.profile_photo_at = utcnow()
    uploads.save_and_commit(db, key, data, MEDIA_TYPES[extension], previous_key)
    db.refresh(user)


def delete_profile_photo(db: Session, user: User) -> None:
    db.refresh(user, with_for_update=True)
    previous_key = _photo_key(user)
    user.profile_photo_key = None
    user.profile_photo_ext = None
    user.profile_photo_at = None
    db.commit()
    uploads.discard(previous_key)
