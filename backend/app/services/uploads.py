"""Private Cloud Storage uploads, using the same bucket API in every environment."""

from __future__ import annotations

import logging
from functools import lru_cache
from urllib.parse import quote

from fastapi import Response
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.domain.errors import DomainError

logger = logging.getLogger(__name__)


class UploadStorage:
    def __init__(self, settings, bucket=None):
        self.settings = settings
        self._bucket = bucket

    def _cloud_bucket(self):
        if self._bucket is None:
            from google.cloud import storage

            self._bucket = storage.Client(project=self.settings.gcp_project_id).bucket(
                self.settings.upload_bucket
            )
        return self._bucket

    def write(self, key: str, data: bytes, content_type: str) -> None:
        try:
            blob = self._cloud_bucket().blob(key)
            blob.cache_control = "private, no-store"
            blob.upload_from_string(
                data,
                content_type=content_type,
                if_generation_match=0,
                timeout=30,
            )
        except Exception as exc:
            self._unavailable("write", exc)

    def read(self, key: str) -> bytes | None:
        from google.api_core.exceptions import NotFound

        try:
            return self._cloud_bucket().blob(key).download_as_bytes(timeout=30)
        except NotFound:
            return None
        except Exception as exc:
            self._unavailable("read", exc)

    def delete(self, key: str) -> None:
        from google.api_core.exceptions import NotFound

        try:
            self._cloud_bucket().blob(key).delete(timeout=30)
        except NotFound:
            pass
        except Exception as exc:
            self._unavailable("delete", exc)

    @staticmethod
    def _unavailable(operation: str, error: Exception):
        # Do not log credentials, file contents, or provider response bodies.
        logger.warning("Upload storage %s failed (%s)", operation, type(error).__name__)
        raise DomainError(
            "File storage is temporarily unavailable. Please try again.", status_code=503
        ) from error


@lru_cache
def get_storage() -> UploadStorage:
    return UploadStorage(get_settings())


def object_key(relative_key: str) -> str:
    # Cloud Storage prefixes appear automatically on the first upload.
    return f"{get_storage().settings.upload_prefix}/{relative_key}"


def discard(key: str | None) -> None:
    if key:
        try:
            get_storage().delete(key)
        except DomainError:
            # A committed metadata change remains valid even when cleanup fails.
            logger.warning("Upload cleanup failed for %s; an unreferenced object may remain", key)


def save_and_commit(
    db: Session,
    key: str,
    data: bytes,
    content_type: str,
    previous_key: str | None = None,
) -> None:
    storage = get_storage()
    storage.write(key, data, content_type)
    try:
        db.commit()
    except Exception:
        db.rollback()
        discard(key)
        raise
    discard(previous_key)


def file_response(data: bytes, media_type: str, filename: str | None = None) -> Response:
    headers = {"Cache-Control": "private, no-store"}
    if filename:
        headers["Content-Disposition"] = "attachment; filename*=UTF-8''" + quote(filename, safe="")
    return Response(content=data, media_type=media_type, headers=headers)
