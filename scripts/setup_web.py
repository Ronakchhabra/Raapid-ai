"""Install the frontend dependencies, once the Next.js app exists (it is added in phase P6)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web"


def main() -> None:
    if not (WEB / "package.json").exists():
        print("web/ not created yet (phase P6); skipping npm install.")
        return
    npm = shutil.which("npm")
    if not npm:
        raise SystemExit("npm not found. Install Node.js 20+.")
    subprocess.run([npm, "--prefix", str(WEB), "install"], check=True)


if __name__ == "__main__":
    main()
