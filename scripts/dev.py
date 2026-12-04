"""Start the API and the web dev server together; Ctrl+C stops both. Works on Windows, macOS and Linux."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402


def _stop(proc: subprocess.Popen) -> None:
    """Stop a process and its children (npm and uvicorn --reload both spawn child processes)."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
    else:
        os.killpg(proc.pid, signal.SIGTERM)


def main() -> int:
    settings = get_settings()
    commands = [
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            settings.api_host,
            "--port",
            str(settings.api_port),
            "--reload",
            "--reload-dir",
            "app",
            "--workers",
            "1",
        ],
    ]
    npm = shutil.which("npm")
    if npm and (ROOT / "web" / "package.json").exists():
        commands.append([npm, "--prefix", "web", "run", "dev", "--", "--port", str(settings.web_port)])
    else:
        print("web/ or npm not available; starting the API only.")
    procs = [subprocess.Popen(c, cwd=ROOT, start_new_session=os.name != "nt") for c in commands]
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for proc in procs:
            _stop(proc)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
