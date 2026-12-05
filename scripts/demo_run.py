"""Live end-to-end demo: an answered question, a tool-using one, a refusal and a PHI interrupt.

Goes through the HTTP API (the running one, or the same app in-process) and writes docs/DEMO_TRANSCRIPT.md.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from app.cli import api_is_up  # noqa: E402
from app.config import get_settings  # noqa: E402

OUTPUT = ROOT / "docs" / "DEMO_TRANSCRIPT.md"
QUESTIONS = {
    "E01": "Answered from a table and a chart image",
    "E05": "Multi-document answer using a tool",
    "E09": "Refusal: the corpus does not contain the answer",
}
PHI_ITEM = "E12"


@contextmanager
def client_for_demo() -> Iterator[httpx.Client]:
    settings = get_settings()
    if api_is_up(settings.backend_url):
        code = settings.admin_code.get_secret_value() or settings.access_code.get_secret_value()
        headers = {"x-access-code": code} if code else {}
        with httpx.Client(base_url=settings.backend_url, headers=headers, timeout=300) as client:
            yield client
        return
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.services import build_services

    services = build_services(settings)
    for path in sorted((ROOT / "sample_docs").glob("*.*")):
        services.pipeline.ingest_path(path)  # unchanged files are skipped
    with TestClient(create_app(settings, services)) as client:
        yield client


def post(client: httpx.Client, url: str, body: dict | None = None) -> dict:
    response = client.post(url, json=body)
    response.raise_for_status()
    return response.json()


def block(title: str, request: str, response: dict) -> str:
    return f"## {title}\n\n`{request}`\n\n```json\n{json.dumps(response, indent=2)}\n```\n"


def main() -> None:
    if not get_settings().has_api_key:
        raise SystemExit("GEMINI_API_KEY is not set. Add it to .env; the demo calls the real model.")
    golden = json.loads((ROOT / "evals" / "golden_set.json").read_text(encoding="utf-8"))["items"]
    questions = {i["id"]: i["question"] for i in golden}
    sections = []
    with client_for_demo() as client:
        for item_id, title in QUESTIONS.items():
            answer = post(client, "/api/query", {"query": questions[item_id]})
            print(item_id, answer["status"])
            sections.append(block(f"{item_id}: {title}", f"POST /api/query  {questions[item_id]!r}", answer))
        session = post(client, "/api/session")["session_id"]
        paused = post(client, "/api/chat", {"session_id": session, "message": questions[PHI_ITEM]})
        print(PHI_ITEM, paused["status"])
        sections.append(block(f"{PHI_ITEM}: PHI interrupt", f"POST /api/chat  {questions[PHI_ITEM]!r}", paused))
        if paused["status"] == "interrupt":
            body = {"session_id": session, "turn_id": paused["turn_id"], "decision": "proceed"}
            resumed = post(client, "/api/chat/resume", body)
            print(PHI_ITEM, "resumed:", resumed["status"])
            sections.append(block(f"{PHI_ITEM}: reviewer chooses proceed", "POST /api/chat/resume", resumed))
        client.delete(f"/api/session/{session}")
    header = (
        f"# Demo transcript\n\nRecorded {datetime.now():%Y-%m-%d %H:%M} by `scripts/demo_run.py` against the real "
        "model. All data is synthetic. Responses are unedited.\n\n"
    )
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(header + "\n".join(sections), encoding="utf-8")
    print("wrote", OUTPUT)


if __name__ == "__main__":
    main()
