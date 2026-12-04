"""Build dist/raapid-clinical-rag.zip from the files Git would track, then check it holds no secrets."""

from __future__ import annotations

import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402

TARGET = ROOT / "dist" / "raapid-clinical-rag.zip"
PREFIX = "raapid-clinical-rag/"
FORBIDDEN_DIRS = {"data", "node_modules", ".venv", ".next", ".git", "__pycache__"}
KEY_LINE = re.compile(rb"^GEMINI_API_KEY=[ \t]*[^\s#]", re.M)


def candidates() -> list[str]:
    command = ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"]
    listed = subprocess.run(command, cwd=ROOT, capture_output=True, check=True).stdout.decode()
    return sorted(name for name in listed.split("\0") if name and allowed(name))


def allowed(name: str) -> bool:
    path = Path(name)
    if path.name.startswith(".env") and path.name != ".env.example":
        return False
    # "data" is only the runtime folder at the root; app/tools/data holds the mock lookup tables.
    if path.parts[0] == "data" or set(path.parts[:-1]) & (FORBIDDEN_DIRS - {"data"}):
        return False
    return path.suffix != ".zip" and (ROOT / path).is_file()


def leaks(archive: Path, key: str) -> list[str]:
    found = []
    with zipfile.ZipFile(archive) as bundle:
        for name in bundle.namelist():
            content = bundle.read(name)
            if KEY_LINE.search(content) or (key and key.encode() in content):
                found.append(name)
    return found


def main() -> None:
    TARGET.parent.mkdir(exist_ok=True)
    names = candidates()
    with zipfile.ZipFile(TARGET, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name in names:
            bundle.write(ROOT / name, PREFIX + name)
    if found := leaks(TARGET, get_settings().gemini_api_key.get_secret_value().strip()):
        TARGET.unlink()
        raise SystemExit(f"refusing to package, possible API key in: {', '.join(found)}")
    print(f"{TARGET}: {len(names)} files, {TARGET.stat().st_size / 1e6:.1f} MB, no API key found")


if __name__ == "__main__":
    main()
