"""The submission zip must never carry secrets or runtime folders."""

from __future__ import annotations

import zipfile

from scripts.package import allowed, leaks


def test_secrets_and_runtime_folders_are_excluded():
    for name in [".env", "web/.env.local", "data/qdrant/meta.json", "web/node_modules/x/index.js"]:
        assert not allowed(name), name
    assert allowed(".env.example") and allowed("app/tools/data/icd10_mock.json")


def test_a_filled_key_is_detected(tmp_path):
    archive = tmp_path / "a.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("ok.env", "GEMINI_API_KEY=\nGEMINI_CHAT_MODEL=x\n")
        bundle.writestr("bad.env", "GEMINI_API_KEY=abc123\n")
        bundle.writestr("copied.txt", "token placeholder-secret here")
    assert leaks(archive, "placeholder-secret") == ["bad.env", "copied.txt"]
