from pathlib import Path

import pytest

from wikianywhere.engines.claude_obsidian.core import Core
from wikianywhere.engines.claude_obsidian.search import Search


@pytest.fixture
def search(core: Core) -> Search:
    return Search(core)


def write(vault: Path, name: str, body: str) -> None:
    page = vault / "wiki/concepts" / f"{name}.md"
    page.parent.mkdir(exist_ok=True)
    page.write_text(f"---\ntype: concept\ntitle: {name}\n---\n\n# {name}\n\n{body}\n")


def test_finds_the_passage_that_matches(search: Search, vault: Path) -> None:
    write(vault, "Tea", "Gyokuro is shaded before harvest.")
    write(vault, "Coffee", "Espresso is brewed under pressure.")

    best = search.query("gyokuro shaded")[0]

    assert best.path == "wiki/concepts/Tea.md"
    assert "Gyokuro is shaded before harvest." in best.text


def test_sees_edits_made_after_the_first_search(search: Search, vault: Path) -> None:
    write(vault, "Tea", "Green tea.")
    search.query("tea")
    write(vault, "Tea", "Now about matcha powder.")

    assert "matcha" in search.query("matcha")[0].text


def test_reuses_the_index_while_nothing_changes(
    search: Search, core: Core, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    original = core.script

    def record(name: str, *arguments: str) -> str:
        calls.append(name)
        return original(name, *arguments)

    monkeypatch.setattr(core, "script", record)
    search.query("wiki")
    calls.clear()
    search.query("vault")

    assert calls == ["retrieve.py"]


def test_no_match_returns_nothing(search: Search) -> None:
    assert search.query("zzzunknownzzz") == []


def test_respects_the_limit(search: Search, vault: Path) -> None:
    for number in range(4):
        write(vault, f"Tea {number}", "Tea is a drink.")

    assert len(search.query("tea drink", limit=2)) == 2


def test_a_query_that_looks_like_an_option_is_still_text(search: Search) -> None:
    assert search.query("--help") == []


def test_finds_accented_words(search: Search, vault: Path) -> None:
    write(vault, "Pan", "La levadura necesita tiempo de fermentación.")

    assert search.query("fermentación")[0].path == "wiki/concepts/Pan.md"
