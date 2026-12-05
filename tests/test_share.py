"""The share script keeps the latest link and codes in one ignored file."""

import sys

from app.config import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "scripts"))

import share  # noqa: E402


def test_the_latest_link_and_codes_are_saved(tmp_path):
    path = tmp_path / "local" / "live_link.txt"
    share.save_details("https://old.trycloudflare.com", {"ACCESS_CODE": "a"}, path)
    share.save_details("https://new.trycloudflare.com", {"ACCESS_CODE": "b", "ADMIN_CODE": "c"}, path)
    saved = path.read_text(encoding="utf-8").splitlines()[1:]
    assert saved == ["PUBLIC_LINK=https://new.trycloudflare.com", "ACCESS_CODE=b", "ADMIN_CODE=c"]
    assert share.DETAILS.parent == REPO_ROOT / "local"
