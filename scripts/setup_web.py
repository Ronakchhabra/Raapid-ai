"""Install the frontend dependencies (cross-platform half of `make setup`)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web"


def main() -> None:
    npm = shutil.which("npm")
    if not npm:
        raise SystemExit("npm not found. Install Node.js 20+.")
    subprocess.run([npm, "install"], cwd=WEB, check=True)


if __name__ == "__main__":
    main()
