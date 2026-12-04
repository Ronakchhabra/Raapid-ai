"""Command line: ingest files, ask questions, delete runtime data.

Embedded Qdrant allows one process at a time, so each command goes through the running API when it is up
and opens the store directly only when it is not.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from pathlib import Path

import httpx
import typer
from rich.console import Console
from rich.table import Table

from app.config import get_settings
from app.ingestion.loaders import SUPPORTED, IngestionError
from app.schemas.ingestion import TERMINAL_STATUSES
from app.services import build_services

cli = typer.Typer(add_completion=False, help=__doc__)
console = Console()
POLL_SECONDS = 1.5


def api_is_up(base: str) -> bool:
    try:
        return httpx.get(f"{base}/api/health", timeout=10).status_code == 200
    except httpx.HTTPError:
        return False


def _files(path: Path) -> list[Path]:
    candidates = sorted(path.iterdir()) if path.is_dir() else [path]
    return [p for p in candidates if p.is_file() and p.suffix.lower().lstrip(".") in SUPPORTED]


def _show(name: str, status: str, counts: dict, warnings: list, error: str | None) -> None:
    console.print(f"{name}: [bold]{status}[/] {counts or ''} {error or ''}")
    for warning in warnings:
        console.print(f"  warning: {warning}", style="yellow")


@cli.command()
def ingest(path: Path) -> None:
    """Ingest a file or every supported file in a folder."""
    settings, files = get_settings(), _files(path)
    if not files:
        raise typer.BadParameter(f"no supported files at {path}")
    base = settings.backend_url
    if api_is_up(base):
        with httpx.Client(base_url=base, timeout=120) as client:
            payload = [("files", (p.name, p.read_bytes())) for p in files]
            response = client.post("/api/documents", files=payload)
            if response.is_error:
                console.print(response.json().get("detail"), style="red")
                raise typer.Exit(1)
            for item in response.json():
                record = item
                while item["doc_id"]:
                    record = client.get(f"/api/documents/{item['doc_id']}").json()
                    if record["status"] in TERMINAL_STATUSES:
                        break
                    time.sleep(POLL_SECONDS)
                status = record.get("status", record.get("job_status"))
                _show(record["name"], status, record.get("counts", {}), record.get("warnings", []), record.get("error"))
        return
    services = build_services(settings)
    try:
        for file in files:
            try:
                r = services.pipeline.ingest_path(file)
                _show(r.name, r.status.value, r.counts, r.warnings, r.error)
            except IngestionError as exc:
                _show(file.name, "rejected", {}, [], str(exc))
    finally:
        services.store.close()


@cli.command()
def ask(question: str, retrieve_only: bool = typer.Option(False, help="Only show ranked chunks")) -> None:
    """Ask one question and print the grounded JSON answer."""
    settings = get_settings()
    if not retrieve_only and api_is_up(settings.backend_url):
        response = httpx.post(f"{settings.backend_url}/api/query", json={"query": question}, timeout=300)
        console.print_json(response.text)
        raise typer.Exit(0 if response.is_success else 1)
    services = build_services(settings)
    try:
        if retrieve_only:
            table = Table("#", "document", "type", "location", "dense", "sparse", "rrf", "rerank")
            for i, hit in enumerate(services.retriever.search(question), start=1):
                scores = [hit.dense_score, hit.sparse_score, hit.rrf_score, hit.rerank_score]
                where = f"p.{hit.page}" if hit.page else hit.sheet or hit.section[:30]
                table.add_row(
                    str(i), hit.doc_name, hit.modality, where, *["-" if s is None else f"{s:.4f}" for s in scores]
                )
            console.print(table)
        else:
            outcome = asyncio.run(services.runner.run(f"cli:{uuid.uuid4().hex}", question, phi_policy="auto_redact"))
            console.print_json(json.dumps(outcome.answer.model_dump()))
    finally:
        services.store.close()


if __name__ == "__main__":
    cli()
