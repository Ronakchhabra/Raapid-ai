"""Share the app on a temporary public URL through a Cloudflare quick tunnel. Ctrl+C takes it down.

Protection is switched on before anything is exposed: a code per role (viewer, editor, admin) and a question limit.
Codes set in `.env` are kept; missing ones are generated.
Only the web server is tunnelled; the API stays on this machine behind it. Synthetic data only.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from dev import _stop  # noqa: E402

from app.config import get_settings  # noqa: E402

TUNNEL_URL = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
QUESTIONS_PER_HOUR = "60"
DETAILS = ROOT / "local" / "live_link.txt"  # ignored by Git and left out of the zip


def _start(command: list[str], env: dict[str, str], **kwargs) -> subprocess.Popen:
    return subprocess.Popen(command, cwd=ROOT, env=env, start_new_session=os.name != "nt", **kwargs)


def _wait_for(url: str, proc: subprocess.Popen, seconds: int = 120) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and proc.poll() is None:
        try:
            with urllib.request.urlopen(url, timeout=5):
                return
        except OSError:
            time.sleep(1)
    raise SystemExit(f"{url} did not come up. Is another copy of the app still running?")


def _public_url(tunnel: subprocess.Popen) -> str:
    found: list[str] = []
    ready = threading.Event()

    def read() -> None:  # keeps draining the log, so the tunnel never blocks on a full pipe
        for line in tunnel.stderr:
            if not found and (match := TUNNEL_URL.search(line)):
                found.append(match.group())
                ready.set()

    threading.Thread(target=read, daemon=True).start()
    if not ready.wait(60):
        raise SystemExit("cloudflared did not report a public URL. Check the network connection.")
    return found[0]


def save_details(url: str, codes: dict[str, str], path: Path = DETAILS) -> None:
    """Keep the latest link and codes in one place. The file holds secrets."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"PUBLIC_LINK={url}", *(f"{name}={code}" for name, code in codes.items())]
    path.write_text("\n".join([f"# saved {datetime.now():%Y-%m-%d %H:%M}", *lines, ""]), encoding="utf-8")


def main() -> int:
    settings = get_settings()
    cloudflared = os.environ.get("CLOUDFLARED") or shutil.which("cloudflared")
    npm = shutil.which("npm")
    if not cloudflared or not npm:
        raise SystemExit("Needs npm and cloudflared on PATH (or CLOUDFLARED=<path to cloudflared>).")
    configured = {
        "ACCESS_CODE": settings.access_code,
        "EDITOR_CODE": settings.editor_code,
        "ADMIN_CODE": settings.admin_code,
    }
    codes = {name: value.get_secret_value() or secrets.token_urlsafe(12) for name, value in configured.items()}
    env = {**os.environ, **codes, "RATE_LIMIT_PER_HOUR": QUESTIONS_PER_HOUR}
    local_web = f"http://127.0.0.1:{settings.web_port}"

    print("building the web app...", flush=True)
    subprocess.run([npm, "--prefix", "web", "run", "build"], cwd=ROOT, env=env, check=True)

    procs: list[subprocess.Popen] = []
    try:
        api = [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1"]
        procs.append(_start([*api, "--port", str(settings.api_port), "--workers", "1"], env))
        _wait_for(f"http://127.0.0.1:{settings.api_port}/api/health", procs[-1])
        web = [npm, "--prefix", "web", "run", "start", "--", "-H", "127.0.0.1", "-p", str(settings.web_port)]
        procs.append(_start(web, env))
        _wait_for(local_web, procs[-1])
        tunnel = _start(
            [cloudflared, "tunnel", "--no-autoupdate", "--url", local_web],
            env,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        procs.append(tunnel)
        url = _public_url(tunnel)
        print(f"\nPublic link  : {url}")
        print(f"Viewer code  : {codes['ACCESS_CODE']}   (ask questions)")
        print(f"Editor code  : {codes['EDITOR_CODE']}   (ask, upload)")
        print(f"Admin code   : {codes['ADMIN_CODE']}   (ask, upload, delete)")
        save_details(url, codes)
        print(f"Saved to     : {DETAILS}")
        print("Ctrl+C to take it down.\n", flush=True)
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
        print("a process stopped; taking the link down")
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        for proc in reversed(procs):
            _stop(proc)


if __name__ == "__main__":
    raise SystemExit(main())
