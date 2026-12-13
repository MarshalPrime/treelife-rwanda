"""Private object storage, authorization, replacement and rollback behavior."""

from unittest.mock import Mock

import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.db.session import SessionLocal
from app.domain.errors import DomainError
from app.models.entities import User
from app.services import uploads
from tests.conftest import auth, make_species
from tests.test_carbon import PNG, _request


@pytest.fixture
def cloud(isolated_uploads):
    return isolated_uploads


def test_missing_cloud_file_is_distinct_from_provider_failure(cloud):
    storage = uploads.get_storage()
    assert storage.read("profiles/missing.png") is None
    cloud.fail_writes = True
    with pytest.raises(DomainError) as error:
        storage.write("profiles/new.png", PNG, "image/png")
    assert error.value.status_code == 503
    assert "provider details" not in error.value.message


def test_failed_database_commit_preserves_old_object(cloud):
    cloud.objects["profiles/old.png"] = PNG
    db = Mock()
    db.commit.side_effect = RuntimeError("database failure")
    with pytest.raises(RuntimeError, match="database failure"):
        uploads.save_and_commit(db, "profiles/new.png", PNG, "image/png", "profiles/old.png")
    db.rollback.assert_called_once()
    assert cloud.objects == {"profiles/old.png": PNG}


def test_cleanup_failure_does_not_invalidate_committed_upload(cloud):
    cloud.objects["profiles/old.png"] = PNG
    cloud.fail_deletes = True
    db = Mock()
    uploads.save_and_commit(db, "profiles/new.png", PNG, "image/png", "profiles/old.png")
    db.commit.assert_called_once()
    assert cloud.objects["profiles/new.png"] == PNG


def test_profile_cloud_replacement_and_legacy_reads(client, accounts, cloud):
    headers = auth(accounts)
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == accounts["field_officer"]["email"]))
        user.profile_photo_ext = "png"
        user.profile_photo_key = None
        old_key = f"profiles/{user.id}.png"
        db.commit()
    cloud.objects[old_key] = PNG
    assert client.get("/api/v1/profile/photo", headers=headers).content == PNG
    assert client.get("/api/v1/profile/photo").status_code == 401
    for _ in range(2):
        saved = client.post(
            "/api/v1/profile/photo", headers=headers, files={"file": ("face.png", PNG, "image/png")}
        )
        assert saved.status_code == 200, saved.text
        loaded = client.get("/api/v1/profile/photo", headers=headers)
        assert loaded.content == PNG
        assert loaded.headers["cache-control"] == "private, no-store"
        assert len(cloud.objects) == 1
    assert old_key not in cloud.objects
    assert cloud.calls[0][0] != cloud.calls[1][0]
    assert cloud.calls[0][1:] == ("image/png", "private, no-store")
    cloud.fail_writes = True
    failed = client.post(
        "/api/v1/profile/photo", headers=headers, files={"file": ("face.png", PNG, "image/png")}
    )
    assert failed.status_code == 503
    assert client.get("/api/v1/profile/photo", headers=headers).content == PNG
    cloud.fail_writes = False
    assert client.delete("/api/v1/profile/photo", headers=headers).status_code == 204
    assert not cloud.objects


def test_carbon_cloud_documents_and_measurement_photos(client, accounts, cloud):
    officer, admin = auth(accounts), auth(accounts, "admin")
    authorization = _request(client, accounts).json()["id"]
    saved = client.post(
        f"/api/v1/carbon/authorization/{authorization}/documents",
        headers=officer,
        files={"file": ("certificate.png", PNG, "image/png")},
    )
    assert saved.status_code == 200, saved.text
    document = saved.json()["documents"][0]["id"]
    url = f"/api/v1/carbon/documents/{document}"
    loaded = client.get(url, headers=officer)
    assert loaded.content == PNG
    assert "attachment;" in loaded.headers["content-disposition"]
    assert client.get(url, headers=admin).status_code == 200
    assert client.get(url, headers=auth(accounts, "viewer")).status_code == 403
    approved = client.post(
        f"/api/v1/carbon/authorizations/{authorization}/decision",
        headers=admin,
        json={"decision": "approve"},
    )
    assert approved.status_code == 200, approved.text
    species = make_species(client, accounts, "Grevillea robusta", "Grevillea")
    measured = client.post(
        "/api/v1/carbon/measurements",
        headers=officer,
        json={
            "species_id": species["id"],
            "species_verified": True,
            "latitude": -1.5,
            "longitude": 29.6,
            "dbh_cm": 20,
            "height_m": 8,
            "status": "surviving",
            "measured_on": "2026-11-01",
        },
    )
    assert measured.status_code == 201, measured.text
    url = f"/api/v1/carbon/measurements/{measured.json()['id']}/photo"
    for _ in range(2):
        saved = client.post(url, headers=officer, files={"file": ("tree.png", PNG, "image/png")})
        assert saved.status_code == 200, saved.text
        assert client.get(url, headers=officer).content == PNG
    assert len(cloud.objects) == 2  # one evidence file and the latest measurement photo
    assert client.get(url, headers=auth(accounts, "viewer")).status_code == 403


def test_cloud_settings_require_designated_location():
    common = dict(
        _env_file=None,
        app_env="production",
        secret_key="x" * 32,
        database_url="postgresql://test:test@localhost/config_test",
        cors_origins="https://example.com",
        access_token_expire_minutes=60,
        gcp_project_id="test-project",
        upload_prefix="/tree-uploads/",
    )
    configured = Settings(**common, upload_bucket="private-test")
    assert configured.upload_prefix == "tree-uploads"
    with pytest.raises(ValueError):
        Settings(**common, upload_bucket="")
