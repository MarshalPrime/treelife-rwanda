"""Docker publishing follows routing settings independently of native host CLIs."""

import json
from pathlib import Path

import pytest

from app import dev


@pytest.mark.parametrize(
    "value",
    [
        "",
        "/",
        "http://remote.test:8007",
        "http://localhost:bad",
        "http://localhost:0",
        "http://localhost:65536",
    ],
)
def test_local_api_origin_rejects_nonlocal_or_invalid_addresses(value):
    with pytest.raises(SystemExit, match="NEXT_PUBLIC_API_URL"):
        dev.local_origin(value, "NEXT_PUBLIC_API_URL")


def test_local_api_origin_keeps_custom_port():
    assert dev.local_origin("http://127.0.0.1:8007", "NEXT_PUBLIC_API_URL") == ("127.0.0.1", 8007)


def test_web_uses_first_local_trusted_origin(monkeypatch):
    monkeypatch.setenv(
        "CORS_ORIGINS", "https://production.test,http://localhost:3006,http://127.0.0.1:3006"
    )
    assert dev.web_origin() == ("localhost", 3006)


def test_docker_uses_the_two_routing_values(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text(
        "NEXT_PUBLIC_API_URL=http://127.0.0.1:8007\nCORS_ORIGINS=http://localhost:3006\n"
    )
    monkeypatch.setenv("NEXT_PUBLIC_API_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000")
    monkeypatch.setattr(dev, "REPO_ROOT", tmp_path)

    def compose(args):
        ports = json.loads(Path(args[args.index("-f", args.index("-f") + 1) + 1]).read_text())
        assert ports["services"]["api"]["ports"] == [
            {"target": 8000, "published": "8007", "host_ip": "127.0.0.1"}
        ]
        assert ports["services"]["web"]["ports"] == [
            {"target": 3000, "published": "3006", "host_ip": "127.0.0.1"}
        ]
        assert args[-2:] == ["config", "--quiet"]
        return 0

    monkeypatch.setattr(dev.subprocess, "call", compose)
    with pytest.raises(SystemExit) as result:
        dev.main(["config", "--quiet"])
    assert result.value.code == 0
