"""The workflows that teach Claude how to use the tools."""

from pathlib import Path
from typing import Literal, get_args

SkillName = Literal[
    "wiki",
    "wiki-ingest",
    "wiki-query",
    "save",
    "wiki-lint",
    "wiki-mode",
    "wiki-fold",
    "autoresearch",
    "think",
    "canvas",
    "obsidian-bases",
    "obsidian-markdown",
    "defuddle",
]
SKILL_NAMES: tuple[SkillName, ...] = get_args(SkillName)


def skills_directory() -> Path:
    """Return the folder that holds one directory per skill."""
    return Path(__file__).resolve().parent


def skill_text(name: SkillName) -> str:
    """Return a skill's instructions."""
    return (skills_directory() / name / "SKILL.md").read_text("utf-8")
