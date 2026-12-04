"""Citation marker parsing: a marker the parser cannot read must be an error, never ignored."""

from __future__ import annotations

import pytest

from app.agent.validate import malformed_markers, markers


@pytest.mark.parametrize("token", ["[C7-C9]", "[c2]", "[C 3]", "[C1; C2]", "[C4, p. 2]"])
def test_unreadable_markers_are_reported_even_next_to_a_valid_one(token):
    assert malformed_markers(f"BNP fell [C1] and recovered {token}.") == [token]


def test_valid_markers_and_ordinary_brackets_are_accepted():
    text = "Both [C1] and [C1, C2] hold [see note] and [CKD stage 4]."
    assert not malformed_markers(text) and markers(text) == ["C1", "C2"]
