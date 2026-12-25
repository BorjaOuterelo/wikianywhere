"""What a change may do, and what stops it."""

import hashlib
import unicodedata
from pathlib import Path
from typing import Any

import pytest

from wikianywhere.engines.base import EngineError, PageChangedError
from wikianywhere.engines.plain.draft import Draft, PlainChange, draft
from wikianywhere.engines.plain.pages import parse
from wikianywhere.vault import Vault

PNG = b"\x89PNG\r\n\x1a\n\x00\xff"
FILES = {
    "wiki/rules.md": "# Rules\n",
    "wiki/index.md": "# Index\n\n- [[wiki/Bike]]: my bike\n",
    "wiki/log.md": "# Log\n",
    "wiki/Bike.md": "---\nsummary: My bike\n---\n\nIt has [[Pads]].\n",
    "wiki/parts/Pads.md": "---\nsummary: Pads\n---\n\nFor the [[Bike]]. Pads, pads.\n",
    "raw/manual.md": "The manual.\n",
}


@pytest.fixture
def wiki(tmp_path: Path) -> Path:
    for path, text in FILES.items():
        put(tmp_path, path, text.encode())
    put(tmp_path, "raw/photo.png", PNG)
    put(tmp_path, "wiki/files/photo.png", PNG)
    return tmp_path


def put(wiki: Path, path: str, data: bytes) -> None:
    (wiki / path).parent.mkdir(parents=True, exist_ok=True)
    (wiki / path).write_bytes(data)


def make(wiki: Path, **fields: Any) -> Draft:
    found = [p.relative_to(wiki).as_posix() for p in wiki.rglob("*") if p.is_file()]
    pages = {
        path: parse(path, (wiki / path).read_text())
        for path in found
        if path.startswith("wiki/") and path.endswith(".md")
    }
    change = PlainChange.model_validate({"title": "Test", **fields})
    return draft(change, Vault(wiki, folders=("wiki", "raw")), pages, found)


def page(path: str = "wiki/New.md", text: str = "New.", summary: str = "New") -> dict[str, Any]:
    head = f"---\nsummary: {summary}\n---\n\n" if summary else ""
    return {"path": path, "content": f"{head}{text}\n"}


def edit(path: str, old: str, new: str) -> dict[str, Any]:
    return {"path": path, "edits": [{"old": old, "new": new}]}


def sha(wiki: Path, path: str) -> str:
    return hashlib.sha256((wiki / path).read_bytes()).hexdigest()


def test_a_new_page_and_an_edit(wiki: Path) -> None:
    made = make(wiki, files=[page(), edit("wiki/Bike.md", "It has", "It uses")])

    assert made.problems == []
    assert made.after["wiki/Bike.md"] == FILES["wiki/Bike.md"].replace("has", "uses").encode()
    assert [(f.path, f.action, f.added, f.removed) for f in made.files()] == [
        ("wiki/New.md", "create", 5, 0),
        ("wiki/Bike.md", "replace", 1, 1),
    ]


@pytest.mark.parametrize(("old", "reason"), [("nope", "not found"), ("ads", "more than once")])
def test_an_edit_must_match_exactly_once(wiki: Path, old: str, reason: str) -> None:
    with pytest.raises(EngineError, match=reason):
        make(wiki, files=[edit("wiki/parts/Pads.md", old, "x")])


def test_replacing_a_page_needs_its_hash(wiki: Path) -> None:
    with pytest.raises(EngineError, match="expected_sha256"):
        make(wiki, files=[page("wiki/Bike.md")])
    with pytest.raises(PageChangedError):
        make(wiki, files=[{**page("wiki/Bike.md"), "expected_sha256": "0" * 64}])

    good = make(
        wiki, files=[{**page("wiki/Bike.md"), "expected_sha256": sha(wiki, "wiki/Bike.md")}]
    )
    assert good.problems == []


def test_moving_a_page_corrects_links_in_other_pages(wiki: Path) -> None:
    made = make(wiki, kind="tidy", moves=[{"path": "wiki/parts/Pads.md", "to": "wiki/Brakes.md"}])

    assert made.problems == []
    assert made.after["wiki/parts/Pads.md"] is None
    assert made.after["wiki/Brakes.md"] == FILES["wiki/parts/Pads.md"].encode()
    assert b"It has [[Brakes]]." in (made.after["wiki/Bike.md"] or b"")
    assert "wiki/index.md" not in made.after
    assert [(f.path, f.action, f.source) for f in made.files()] == [
        ("wiki/Brakes.md", "move", "wiki/parts/Pads.md"),
        ("wiki/Bike.md", "replace", None),
    ]


def test_a_page_can_be_moved_and_edited_together(wiki: Path) -> None:
    made = make(
        wiki,
        moves=[{"path": "wiki/parts/Pads.md", "to": "wiki/Brakes.md"}],
        files=[
            edit("wiki/Brakes.md", "For the", "Only for the"),
            edit("wiki/Bike.md", "[[Pads]]", "[[Pads|pads]]"),
        ],
    )

    assert b"Only for the [[Bike]]" in (made.after["wiki/Brakes.md"] or b"")
    assert b"[[Brakes|pads]]" in (made.after["wiki/Bike.md"] or b"")


def test_a_picture_moves_byte_for_byte(wiki: Path) -> None:
    made = make(wiki, moves=[{"path": "wiki/files/photo.png", "to": "wiki/pads.png"}])

    assert made.problems == []
    assert made.after == {"wiki/pads.png": PNG, "wiki/files/photo.png": None}


@pytest.mark.parametrize(
    ("path", "to"),
    [
        ("raw/photo.png", "wiki/photo.png"),
        ("wiki/Bike.md", "raw/Bike.md"),
        ("raw/manual.md", "raw/other.md"),
        ("raw/manual.md", "wiki/manual.md"),
        ("wiki/index.md", "wiki/other.md"),
        ("wiki/log.md", "wiki/other.md"),
        ("wiki/rules.md", "wiki/other.md"),
        ("wiki/Bike.md", "wiki/rules.md"),
        ("wiki/files/photo.png", "raw/new.png"),
        ("wiki/Bike.md", "wiki/parts/Pads.md"),
        ("wiki/Bike.md", "wiki/Bike.txt"),
        ("wiki/Bike.md", "../x.md"),
        ("wiki/nope.md", "wiki/x.md"),
    ],
)
def test_other_moves_are_refused(wiki: Path, path: str, to: str) -> None:
    assert refused(wiki, moves=[{"path": path, "to": to}])


def refused(wiki: Path, **fields: Any) -> bool:
    try:
        return bool(make(wiki, **fields).problems)
    except EngineError:
        return True


def test_a_source_can_be_added_but_never_changed(wiki: Path) -> None:
    assert not make(wiki, files=[{"path": "raw/new.md", "content": "New.\n"}]).problems
    source = "raw/manual.md"
    assert refused(wiki, files=[edit(source, "The", "A")])
    assert refused(wiki, files=[{**page(source), "expected_sha256": sha(wiki, source)}])
    assert refused(wiki, deletes=[{"path": source, "expected_sha256": sha(wiki, source)}])


def test_a_page_can_be_deleted(wiki: Path) -> None:
    pads = "wiki/parts/Pads.md"
    made = make(wiki, deletes=[{"path": pads, "expected_sha256": sha(wiki, pads)}])

    assert made.problems == []
    assert made.after == {pads: None}
    assert made.files()[0].action == "delete"
    assert "wiki/Bike.md" in " ".join(made.warnings)
    with pytest.raises(PageChangedError):
        make(wiki, deletes=[{"path": pads, "expected_sha256": "0" * 64}])


@pytest.mark.parametrize("path", ["wiki/index.md", "wiki/log.md", "wiki/rules.md"])
def test_index_log_and_rules_cant_be_deleted(wiki: Path, path: str) -> None:
    assert refused(wiki, deletes=[{"path": path, "expected_sha256": sha(wiki, path)}])


def test_the_log_is_written_by_the_server(wiki: Path) -> None:
    assert refused(wiki, files=[edit("wiki/log.md", "Log", "Lies")])


def test_the_index_can_only_be_tidied(wiki: Path) -> None:
    change = edit("wiki/index.md", "my bike", "the gravel bike")

    assert refused(wiki, kind="save", files=[change])
    assert not make(wiki, kind="tidy", files=[change]).problems


def rules(wiki: Path, lines: int = 3) -> dict[str, Any]:
    text = "# Rules\n" + "Write in Spanish.\n" * (lines - 1)
    return {
        "path": "wiki/rules.md",
        "content": text,
        "expected_sha256": sha(wiki, "wiki/rules.md"),
    }


def test_a_change_of_the_rules_contains_nothing_else(wiki: Path) -> None:
    made = make(wiki, kind="rules", files=[rules(wiki)])

    assert made.problems == []
    [warning] = made.warnings
    assert "Write in Spanish.\nWrite in Spanish." in warning
    assert "clear yes" in warning
    assert refused(wiki, kind="rules", files=[rules(wiki), page()])
    assert refused(
        wiki,
        kind="rules",
        files=[rules(wiki)],
        moves=[{"path": "wiki/Bike.md", "to": "wiki/B.md"}],
    )
    assert refused(wiki, kind="rules", files=[page()])


def test_only_kind_rules_may_touch_the_rules(wiki: Path) -> None:
    for kind in ("add", "save", "tidy"):
        assert refused(wiki, kind=kind, files=[rules(wiki)])
    capitals = {"path": "wiki/Rules.md", "content": "---\nsummary: x\n---\n"}
    assert refused(wiki, files=[capitals])


def test_the_rules_stay_short(wiki: Path) -> None:
    assert not make(wiki, kind="rules", files=[rules(wiki, 200)]).problems
    assert refused(wiki, kind="rules", files=[rules(wiki, 201)])


def test_a_new_page_needs_a_summary(wiki: Path) -> None:
    [problem] = make(wiki, files=[page(summary="")]).problems

    assert "summary" in problem
    assert not make(wiki, files=[page("wiki/data.base", summary="")]).problems


def test_a_link_to_a_missing_page_is_a_warning(wiki: Path) -> None:
    made = make(
        wiki, files=[page(text="See [[Bike]], [[Wheels]] and [[Other]]."), page("wiki/Other.md")]
    )

    assert made.problems == []
    assert "Wheels" in " ".join(made.warnings)
    assert "[[Bike]]" not in " ".join(made.warnings)
    assert "[[Other]]" not in " ".join(made.warnings)


def test_a_new_page_that_nothing_links_to_is_a_warning(wiki: Path) -> None:
    alone = make(wiki, files=[page()])
    linked = make(wiki, files=[page(), edit("wiki/Bike.md", "[[Pads]]", "[[Pads]] and [[New]]")])

    assert "nothing links to wiki/New.md" in " ".join(alone.warnings)
    assert linked.warnings == []


def test_a_name_that_differs_only_in_capitals_is_a_problem(wiki: Path) -> None:
    assert refused(wiki, files=[page("wiki/bike.md")])


@pytest.mark.parametrize("name", ["a|b", "a#b", "a[b", "a^b"])
def test_a_name_that_links_cant_hold_is_a_problem(wiki: Path, name: str) -> None:
    assert refused(wiki, files=[page(f"wiki/{name}.md")])


def test_a_page_above_100_kb_is_a_problem(wiki: Path) -> None:
    assert refused(wiki, files=[page(text="x" * 100_000)])
    assert not make(wiki, files=[{"path": "raw/long.md", "content": "x" * 200_000}]).problems


def test_an_empty_change_is_refused(wiki: Path) -> None:
    with pytest.raises(EngineError, match="nothing"):
        make(wiki)


def test_the_same_page_twice_is_refused(wiki: Path) -> None:
    with pytest.raises(EngineError, match="twice"):
        make(wiki, files=[page(), page()])


def test_an_edit_finds_a_page_from_a_mac(wiki: Path) -> None:
    mac = unicodedata.normalize("NFD", "wiki/Cámara.md")
    put(wiki, mac, b"---\nsummary: x\n---\nOld.\n")

    made = make(wiki, files=[edit("wiki/Cámara.md", "Old", "New")])

    assert list(made.after) == [mac]


def test_a_page_that_isnt_utf8_is_explained(wiki: Path) -> None:
    put(wiki, "wiki/Latin.md", "ñ".encode("latin-1"))

    with pytest.raises(EngineError, match="UTF-8"):
        make_with_broken_page(wiki)


def make_with_broken_page(wiki: Path) -> Draft:
    change = PlainChange.model_validate({"title": "x", "files": [edit("wiki/Latin.md", "a", "b")]})
    return draft(change, Vault(wiki), {}, ["wiki/Latin.md"])


MERGE = {"moves": [{"path": "wiki/Bike.md", "to": "wiki/Bicycle.md"}]}


def test_a_moved_page_and_one_that_links_to_it_change_together(wiki: Path) -> None:
    pads = "wiki/parts/Pads.md"
    new = {**page(pads, "Only for the [[Bike]]."), "expected_sha256": sha(wiki, pads)}

    made = make(wiki, **MERGE, files=[new])

    assert made.problems == []
    assert b"Only for the [[Bicycle]]." in (made.after[pads] or b"")


def test_an_edit_uses_the_text_that_was_read(wiki: Path) -> None:
    pads = "wiki/parts/Pads.md"

    made = make(wiki, **MERGE, files=[edit(pads, "For the [[Bike]].", "On the [[Bike]].")])

    assert b"On the [[Bicycle]]." in (made.after[pads] or b"")


def test_a_page_that_links_to_a_moved_one_can_be_deleted(wiki: Path) -> None:
    pads = "wiki/parts/Pads.md"

    made = make(wiki, **MERGE, deletes=[{"path": pads, "expected_sha256": sha(wiki, pads)}])

    assert made.after[pads] is None


def test_a_moved_page_can_change_under_its_new_name(wiki: Path) -> None:
    made = make(wiki, **MERGE, files=[edit("wiki/Bicycle.md", "It has", "It needs")])

    assert b"It needs [[Pads]]" in (made.after["wiki/Bicycle.md"] or b"")
    with pytest.raises(EngineError, match=r"wiki/Bicycle\.md: give its changes under that name"):
        make(wiki, **MERGE, files=[edit("wiki/Bike.md", "It has", "It needs")])


def test_rules_dont_stop_a_move(wiki: Path) -> None:
    (wiki / "wiki/rules.md").write_text("# Rules\n\nSee [[Bike]].\n")

    made = make(wiki, **MERGE)

    assert made.problems == []
    assert "wiki/rules.md" not in made.after
    assert any("wiki/rules.md links to wiki/Bike.md" in warning for warning in made.warnings)
