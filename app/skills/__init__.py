"""Every prompt is a skill: `app/skills/<name>/SKILL.md`, YAML frontmatter followed by the instructions."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

SKILL_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    version: int
    instructions: str
    allowed_tools: tuple[str, ...] = ()  # tools the model may call while following this skill


@lru_cache
def load_skill(name: str) -> Skill:
    text = (SKILL_DIR / name / "SKILL.md").read_text(encoding="utf-8")
    _, header, body = text.split("---", 2)
    meta = yaml.safe_load(header)
    if meta["name"] != name:
        raise ValueError(f"skill '{name}' calls itself '{meta['name']}'")
    return Skill(
        name=name,
        description=meta["description"],
        version=meta["metadata"]["version"],
        instructions=body.strip(),
        allowed_tools=tuple(meta.get("allowed-tools", "").split()),
    )
