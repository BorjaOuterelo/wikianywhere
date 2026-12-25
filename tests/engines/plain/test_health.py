"""Each problem has a name, and a healthy wiki has none."""

from pathlib import Path

import pytest

from wikianywhere.engines.base import Finding
from wikianywhere.engines.plain import PlainEngine

HEALTHY = {
    "wiki/index.md": "- [[wiki/Tea]]\n- [[wiki/Cup]]\n",
    "wiki/log.md": "Deleted [[Old page]].\n",
    "wiki/rules.md": "Rules.\n",
    "wiki/Tea.md": "---\nsummary: A drink\n---\n\nIn a [[Cup]], says [[raw/book.md]].\n",
    "wiki/Cup.md": "---\nsummary: Holds [[Tea]]\n---\n",
    "raw/book.md": "Tea is a drink.\n",
}


def findings(tmp_path: Path, **changes: str | None) -> list[Finding]:
    return check(tmp_path, {**HEALTHY, **changes})


def check(tmp_path: Path, files: dict[str, str | None]) -> list[Finding]:
    for path, text in files.items():
        if text is not None:
            (tmp_path / "vault" / path).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / "vault" / path).write_text(text)
    return PlainEngine(tmp_path / "vault", tmp_path / "state").check()


def test_a_healthy_wiki_has_no_findings(tmp_path: Path) -> None:
    assert findings(tmp_path) == []


def test_a_new_wiki_has_no_findings(tmp_path: Path) -> None:
    engine = PlainEngine(tmp_path / "vault", tmp_path / "state")
    engine.create()

    assert engine.check() == []


PAGE = "---\nsummary: x\n---\n\n"


@pytest.mark.parametrize(
    ("changes", "kind", "path", "detail"),
    [
        (
            {"wiki/Cup.md": f"{PAGE}[[Tea]] [[Saucer]]"},
            "broken-link",
            "wiki/Cup.md",
            "Saucer",
        ),
        (
            {"wiki/Milk.md": PAGE, "wiki/index.md": "- [[Tea]]\n- [[Cup]]\n- [[Milk]]\n"},
            "orphan",
            "wiki/Milk.md",
            "",
        ),
        ({"wiki/index.md": "- [[Tea]]\n"}, "not-in-index", "wiki/Cup.md", ""),
        ({"wiki/Cup.md": "[[Tea]]"}, "no-summary", "wiki/Cup.md", ""),
        ({"raw/other.md": "x"}, "unused-source", "raw/other.md", ""),
        (
            {"wiki/Cup.md": f"{PAGE}[[Tea]]" + "\nx" * 401, "raw/book.md": "x" * 9999},
            "long-page",
            "wiki/Cup.md",
            "405 lines",
        ),
        (
            {"wiki/Cup.md": "---\nsummary: x\naliases: [tea]\n---\n[[Tea]]"},
            "same-name",
            "wiki/Tea.md",
            "wiki/Cup.md",
        ),
        ({"wiki/Cup.md": f"{PAGE}[[Tea]]" + "x" * 50_000}, "outgrows-sources", "wiki", "50"),
        (
            {"wiki/Tea.sync-conflict-20261225-101500-ABCDEFG.md": "x"},
            "sync-conflict",
            "wiki/Tea.sync-conflict-20261225-101500-ABCDEFG.md",
            "",
        ),
    ],
)
def test_each_problem_is_found(
    tmp_path: Path, changes: dict[str, str | None], kind: str, path: str, detail: str
) -> None:
    [finding] = findings(tmp_path, **changes)

    assert (finding.kind, finding.path) == (kind, path)
    assert detail in finding.detail


def test_a_wiki_without_sources_may_be_large(tmp_path: Path) -> None:
    changes = {
        "raw/book.md": None,
        "wiki/Tea.md": f"{PAGE}[[Cup]]",
        "wiki/Cup.md": f"{PAGE}[[Tea]]" + "x" * 50_000,
    }

    assert findings(tmp_path, **changes) == []
