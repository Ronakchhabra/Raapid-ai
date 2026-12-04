"""Check that every configured Gemini model ID exists for the key in .env. Never prints the key."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings  # noqa: E402
from app.llm import gemini  # noqa: E402


def main() -> int:
    settings = get_settings()
    if not settings.has_api_key:
        print("GEMINI_API_KEY is not set. Copy .env.example to .env, paste your key, then re-run.")
        return 2
    try:
        available = gemini.list_available_models(settings)
    except Exception as exc:  # noqa: BLE001
        print(f"Could not list models: {type(exc).__name__}. Check the key and your network connection.")
        return 1
    missing = 0
    for role, name in settings.configured_models().items():
        found = name in available
        missing += not found
        print(f"{'OK     ' if found else 'MISSING'}  {role:<7} {name}")
    if missing:
        print("\nAvailable Gemini models (pick the closest Flash / Flash-Lite and update .env):")
        for name in sorted(m for m in available if "gemini" in m):
            print("  ", name)
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
