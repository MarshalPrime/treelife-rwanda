"""Publish local Docker ports from routing settings; host servers use native CLIs."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def local_origin(value, setting):
    try:
        url = urlsplit(value.strip())
        port = 80 if url.port is None else url.port
        valid = (
            url.scheme == "http"
            and url.hostname in LOCAL_HOSTS
            and url.path in {"", "/"}
            and not (url.query or url.fragment or url.username or url.password)
            and 0 < port < 65536
        )
    except ValueError:
        valid = False
    if not valid:
        raise SystemExit(f"Set {setting} to a local HTTP origin with a valid port in .env.")
    return url.hostname, port


def web_origin():
    # CORS can trust several origins. The first local HTTP origin serves the web app.
    for value in os.environ.get("CORS_ORIGINS", "").split(","):
        try:
            return local_origin(value, "CORS_ORIGINS")
        except SystemExit:
            continue
    raise SystemExit("CORS_ORIGINS must include a local HTTP origin for development.")


def main(args=None):
    load_dotenv(REPO_ROOT / ".env", override=True)
    args = sys.argv[1:] if args is None else args
    api_host, api_port = local_origin(
        os.environ.get("NEXT_PUBLIC_API_URL", ""), "NEXT_PUBLIC_API_URL"
    )
    web_host, web_port = web_origin()

    # Compose cannot extract ports from URLs. Supply only the derived bindings.
    def binding(host, port, target):
        address = "::1" if host == "::1" else "127.0.0.1"
        return {"target": target, "published": str(port), "host_ip": address}

    overrides = {
        "services": {
            "api": {"ports": [binding(api_host, api_port, 8000)]},
            "web": {"ports": [binding(web_host, web_port, 3000)]},
        }
    }
    with tempfile.TemporaryDirectory(prefix="treelife-compose-") as temporary:
        override = Path(temporary) / "ports.json"
        override.write_text(json.dumps(overrides))
        raise SystemExit(
            subprocess.call(
                [
                    "docker",
                    "compose",
                    "--project-directory",
                    str(REPO_ROOT),
                    "-f",
                    str(REPO_ROOT / "docker-compose.yml"),
                    "-f",
                    str(override),
                    *args,
                ]
            )
        )


if __name__ == "__main__":
    main()
