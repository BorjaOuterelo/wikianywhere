"""`plain` follows Karpathy and Anthropic. Nothing in it comes from claude-obsidian."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3]
SOURCE = ROOT / "src/wikianywhere"
OURS = sorted([*SOURCE.glob("engines/plain/*.*"), *SOURCE.glob("skills/*/SKILL.md")])
THEIRS = [
    *(ROOT / "vendor/claude-obsidian").rglob("*.py"),
    *(ROOT / "vendor/claude-obsidian").rglob("*.md"),
    *(SOURCE / "engines/claude_obsidian/skills").rglob("*.md"),
]
# Shorter runs are everyday Python, such as a list of imports.
WORDS = 10


def runs(path: Path) -> set[tuple[str, ...]]:
    words = re.findall(r"\w+", path.read_text("utf-8", errors="replace").lower())
    return set(zip(*(words[start:] for start in range(WORDS)), strict=False))


@pytest.fixture(scope="module")
def theirs() -> set[tuple[str, ...]]:
    return set().union(*map(runs, THEIRS))


@pytest.mark.parametrize("path", OURS, ids=lambda path: f"{path.parent.name}/{path.name}")
def test_nothing_is_copied(path: Path, theirs: set[tuple[str, ...]]) -> None:
    assert [" ".join(run) for run in runs(path) & theirs] == []


@pytest.mark.parametrize("path", OURS, ids=lambda path: f"{path.parent.name}/{path.name}")
def test_nothing_of_it_is_used(path: Path) -> None:
    text = path.read_text("utf-8")

    assert not re.search(r"claude.obsidian|_bridge|ledger|hot\.md|inbox|\.raw\b", text)
