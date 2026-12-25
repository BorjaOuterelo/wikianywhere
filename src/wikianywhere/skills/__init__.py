"""The workflows that teach Claude how to use the tools."""

from pathlib import Path

GENERAL_SKILLS = Path(__file__).resolve().parent
"""Skills that work with every engine, because they use only the general tools."""


def skill_names(folder: Path) -> tuple[str, ...]:
    """Return the skills in `folder`, which holds one directory for each."""
    return tuple(sorted(file.parent.name for file in folder.glob("*/SKILL.md")))


def skill_text(folder: Path, name: str) -> str:
    """Return a skill's instructions."""
    return (folder / name / "SKILL.md").read_text("utf-8")
