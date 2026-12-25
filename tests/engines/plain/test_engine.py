"""The whole engine: what a change leaves behind, and how it is taken back."""

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from wikianywhere.engines.base import Change, EngineError, PageChangedError, Plan, Receipt
from wikianywhere.engines.plain import PlainEngine
from wikianywhere.engines.plain.draft import PlainChange
from wikianywhere.testing import EngineTests


class TestPlain(EngineTests):
    def make(self, wiki: Path, state: Path) -> PlainEngine:
        return PlainEngine(wiki, state)


@pytest.fixture
def engine(tmp_path: Path) -> PlainEngine:
    engine = PlainEngine(tmp_path / "wiki-folder", tmp_path / "state")
    engine.create()
    return engine


def plan(engine: PlainEngine, title: str = "Test", **fields: Any) -> Plan:
    made = engine.plan(PlainChange.model_validate({"title": title, **fields}))
    assert made.problems == []
    return made


def do(engine: PlainEngine, title: str = "Test", **fields: Any) -> Receipt:
    return engine.apply(plan(engine, title, **fields))


def page(path: str, summary: str = "New", text: str = "Text.") -> dict[str, str]:
    return {"path": path, "content": f"---\nsummary: {summary}\n---\n\n{text}\n"}


def edit(path: str, old: str, new: str) -> dict[str, Any]:
    return {"path": path, "edits": [{"old": old, "new": new}]}


def read(engine: PlainEngine, path: str) -> str:
    return (engine.wiki / path).read_text("utf-8")


def content(engine: PlainEngine) -> dict[str, bytes]:
    return {
        path.relative_to(engine.wiki).as_posix(): path.read_bytes()
        for path in engine.wiki.rglob("*")
        if path.is_file() and path.name != "log.md"
    }


def test_a_new_wiki_has_rules_an_index_and_a_log(engine: PlainEngine) -> None:
    assert set(content(engine)) == {"wiki/rules.md", "wiki/index.md"}
    assert read(engine, "wiki/log.md") == "# Log\n"
    assert (engine.wiki / "raw").is_dir()
    assert len(read(engine, "wiki/rules.md").splitlines()) <= 40


def test_a_folder_of_notes_is_a_wiki_already(tmp_path: Path) -> None:
    (tmp_path / "wiki").mkdir()
    (tmp_path / "wiki/Mine.md").write_text("Mine.")
    engine = PlainEngine(tmp_path, tmp_path.parent / f"{tmp_path.name}-state")

    assert engine.create() is False
    assert "Pages" in engine.open().rules
    do(engine, files=[page("wiki/New.md")])

    assert "[[wiki/New|New]]: New" in read(engine, "wiki/index.md")


def test_a_change_updates_the_index_and_the_log(engine: PlainEngine) -> None:
    receipt = do(engine, "Brake pads", kind="add", note="From the shop.", files=[page("wiki/P.md")])

    assert receipt.paths == ["wiki/P.md", "wiki/index.md", "wiki/log.md"]
    assert "- [[wiki/P|P]]: New" in read(engine, "wiki/index.md")
    log = read(engine, "wiki/log.md")
    assert "] add | Brake pads\n\nFrom the shop.\n\nFiles: [[wiki/P|P]]" in log


def test_a_plain_change_works_too(engine: PlainEngine) -> None:
    made = engine.plan(Change.model_validate({"title": "x", "files": [page("wiki/P.md")]}))

    assert made.problems == []


def test_a_tidy_index_also_gets_the_servers_lines(engine: PlainEngine) -> None:
    do(engine, files=[page("wiki/A.md")])

    do(
        engine,
        kind="tidy",
        files=[edit("wiki/index.md", "## Pages", "## My pages"), page("wiki/B.md")],
    )

    index = read(engine, "wiki/index.md")
    assert "## My pages" in index
    assert index.index("[[wiki/A|A]]") < index.index("[[wiki/B|B]]")


def test_eight_saves_at_once_all_reach_the_index(engine: PlainEngine) -> None:
    plans = [plan(engine, f"Save {n}", files=[page(f"wiki/P{n}.md")]) for n in range(8)]

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(engine.apply, plans))

    index, log = read(engine, "wiki/index.md"), read(engine, "wiki/log.md")
    assert all(f"[[wiki/P{n}|P{n}]]: New" in index for n in range(8))
    assert log.count("] save | Save ") == 8


def test_undo_is_a_preview_of_the_opposite(engine: PlainEngine) -> None:
    before = content(engine)
    do(engine, "Two pages", files=[page("wiki/A.md"), page("wiki/B.md")])
    after = content(engine)

    made = engine.undo(None)

    assert content(engine) == after
    assert [(file.path, file.action) for file in made.files] == [
        ("wiki/A.md", "delete"),
        ("wiki/B.md", "delete"),
    ]
    engine.apply(made)
    assert content(engine) == before
    assert "] undo | Undo: Two pages" in read(engine, "wiki/log.md")
    engine.apply(engine.undo(None))
    assert content(engine) == after


def test_undo_is_refused_if_a_page_changed_since(engine: PlainEngine) -> None:
    receipt = do(engine, files=[page("wiki/A.md"), page("wiki/B.md")])
    do(engine, files=[edit("wiki/B.md", "Text", "Newer text")])

    with pytest.raises(EngineError, match=r"wiki/B\.md"):
        engine.undo(receipt.change_id)


def test_undo_is_refused_if_a_page_changes_before_it_is_applied(engine: PlainEngine) -> None:
    do(engine, files=[page("wiki/A.md")])
    made = engine.undo(None)
    (engine.wiki / "wiki/A.md").write_text("Mine.\n")

    with pytest.raises(PageChangedError):
        engine.apply(made)


def test_undo_brings_back_a_deleted_page(engine: PlainEngine) -> None:
    do(engine, files=[page("wiki/A.md")])
    before = content(engine)
    sha = engine.vault.read("wiki/A.md").sha256
    do(engine, kind="tidy", deletes=[{"path": "wiki/A.md", "expected_sha256": sha}])
    assert "wiki/A" not in read(engine, "wiki/index.md")

    engine.apply(engine.undo(None))

    assert content(engine) == before


def test_undo_of_a_move_puts_everything_back(engine: PlainEngine) -> None:
    (engine.wiki / "wiki/photo.png").write_bytes(b"\x89PNG\x00")
    do(engine, files=[page("wiki/A.md"), page("wiki/B.md", text="See [[A]].")])
    before = content(engine)
    do(
        engine,
        kind="tidy",
        moves=[
            {"path": "wiki/A.md", "to": "wiki/letters/Alpha.md"},
            {"path": "wiki/photo.png", "to": "wiki/letters/photo.png"},
        ],
    )
    assert "[[Alpha]]" in read(engine, "wiki/B.md")

    engine.apply(engine.undo(None))

    assert content(engine) == before


def test_undo_leaves_other_index_lines_alone(engine: PlainEngine) -> None:
    receipt = do(engine, files=[page("wiki/A.md")])
    do(engine, files=[page("wiki/B.md")])

    engine.apply(engine.undo(receipt.change_id))

    index = read(engine, "wiki/index.md")
    assert "[[wiki/B|B]]" in index
    assert "[[wiki/A|A]]" not in index


def test_an_index_that_changed_since_cant_be_put_back(engine: PlainEngine) -> None:
    do(engine, files=[page("wiki/A.md")])
    tidy = do(engine, kind="tidy", files=[edit("wiki/index.md", "## Pages", "## Mine")])
    do(engine, files=[page("wiki/B.md")])

    with pytest.raises(EngineError, match=r"wiki/index\.md"):
        engine.undo(tidy.change_id)


def test_undo_of_rules_asks_for_a_clear_yes(engine: PlainEngine) -> None:
    do(engine, kind="rules", files=[edit("wiki/rules.md", "# Rules", "# Our rules")])

    made = engine.undo(None)

    assert "clear yes" in " ".join(made.warnings)
    assert "# Rules\n" in " ".join(made.warnings)


def test_without_history_undo_says_so(engine: PlainEngine) -> None:
    with pytest.raises(EngineError, match="no history"):
        engine.undo(None)


def test_a_wiki_works_with_an_empty_state_folder(engine: PlainEngine, tmp_path: Path) -> None:
    do(engine, files=[page("wiki/A.md")])

    moved = PlainEngine(engine.wiki, tmp_path / "new machine")

    assert moved.search("text", 5).pages[0].path == "wiki/A.md"
    do(moved, files=[edit("wiki/A.md", "Text", "Words")])
    assert "Words" in read(engine, "wiki/A.md")


def test_open_tells_a_new_chat_what_it_needs(engine: PlainEngine) -> None:
    for number in range(12):
        do(engine, f"Save {number}", files=[page(f"wiki/P{number}.md")])

    seen = engine.open()

    assert seen.rules.startswith("# Rules")
    assert "[[wiki/P3|P3]]: New" in seen.index
    assert "Save 11" in seen.recent
    assert "Save 1\n" not in seen.recent
    assert seen.recent.index("Save 11") < seen.recent.index("Save 10")
    assert [change.title for change in seen.changes][:2] == ["Save 11", "Save 10"]
    assert seen.notes == []


def test_one_unreadable_page_stops_nothing(engine: PlainEngine) -> None:
    (engine.wiki / "wiki/Latin.md").write_bytes("año".encode("latin-1"))
    (engine.wiki / "wiki/Broken.md").write_text("---\naliases: [\n---\n\nA velocipede.\n")
    (engine.wiki / "wiki/index.md").write_bytes("año".encode("latin-1"))

    assert "wiki/index.md" in " ".join(engine.open().notes)
    assert engine.search("velocipede", 5).pages[0].path == "wiki/Broken.md"
    assert "wiki/Latin.md" in [f.path for f in engine.check() if f.kind == "unreadable"]


def test_an_interrupted_change_is_finished_at_the_start(
    engine: PlainEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = plan(engine, files=[page("wiki/A.md")])

    def power_cut(*_: object) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr("wikianywhere.engines.plain.journal.Journal._swap", power_cut)
        with pytest.raises(KeyboardInterrupt):
            engine.apply(made)
    assert not (engine.wiki / "wiki/A.md").exists()

    PlainEngine(engine.wiki, engine.state).warm()

    assert "Text." in read(engine, "wiki/A.md")


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS refuses names that aren't UTF-8")
def test_what_is_skipped_is_a_finding(engine: PlainEngine) -> None:
    (engine.wiki / "raw" / os.fsdecode(b"a\xf1o.pdf")).write_bytes(b"old zip")

    [finding] = [finding for finding in engine.check() if finding.kind == "unreadable"]

    assert finding.path == "raw/a\ufffdo.pdf"


def test_the_latest_entries_come_first_in_a_log_from_elsewhere(engine: PlainEngine) -> None:
    days = [f"## [2026-12-{day:02}] save | Day {day}\n" for day in range(20, 0, -1)]
    (engine.wiki / "wiki/log.md").write_text("# Log\n\n" + "\n".join(days))
    do(engine, "Now", files=[page("wiki/New.md")])

    recent = engine.open().recent

    assert recent.index("Now") < recent.index("Day 20") < recent.index("Day 19")
    assert "Day 1\n" not in recent
