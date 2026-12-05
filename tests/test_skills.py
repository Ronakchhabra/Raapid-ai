"""Every prompt is a well-formed skill."""

import pytest

from app.skills import SKILL_DIR, load_skill

NAMES = sorted(p.parent.name for p in SKILL_DIR.glob("*/SKILL.md"))


@pytest.mark.parametrize("name", NAMES)
def test_skill_loads(name):
    skill = load_skill(name)
    assert skill.description and skill.instructions and skill.version >= 1


def test_every_answer_version_exists():
    assert {"answer-v1", "answer-v2", "answer-v3"} <= set(NAMES)
