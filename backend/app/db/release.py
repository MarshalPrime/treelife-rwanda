"""Cloud Run release job entrypoint: run Alembic migrations, then ensure admin if configured."""

from __future__ import annotations

import subprocess
import sys

from app.db.ensure_admin import main as ensure_admin_main


def main() -> int:
    subprocess.run(["alembic", "upgrade", "head"], check=True)
    return ensure_admin_main()


if __name__ == "__main__":
    sys.exit(main())
