"""The server keeps the index and the log, and leaves the owner's own order alone."""

from datetime import date

from wikianywhere.engines.plain.bookkeeping import Entry, PageChanges, add_entry, update_index
from wikianywhere.engines.plain.pages import Page, Paths, parse

INDEX = """\
# Index

My own words, with a link to [[wiki/bikes/Bike]].

## Things I ride

- [[wiki/bikes/Bike|My bike]]: the best one
  - [[wiki/bikes/Pads|Pads]]: They stop it

## Ideas

- [[wiki/Idea]]
"""
FILES = ["wiki/index.md", "wiki/bikes/Bike.md", "wiki/bikes/Pads.md", "wiki/Idea.md"]


def page(path: str, summary: str | None = "New") -> Page:
    head = f"---\nsummary: {summary}\n---\n" if summary else ""
    return parse(path, f"{head}\nText.\n")


def update(
    text: str = INDEX,
    changed: list[Page] | None = None,
    old: dict[str, Page] | None = None,
    moved: dict[str, str] | None = None,
    deleted: set[str] | None = None,
) -> str:
    changes = PageChanges(changed or [], old or {}, moved or {}, deleted or set())
    after = {*FILES, *(p.path for p in changes.changed), *changes.moved.values()}
    after -= {*changes.moved, *changes.deleted}
    return update_index(text, changes, Paths(FILES), Paths(after))


def difference(new: str, old: str = INDEX) -> tuple[list[str], list[str]]:
    before, after = old.splitlines(), new.splitlines()
    return [x for x in after if x not in before], [x for x in before if x not in after]


def test_a_new_page_goes_next_to_its_neighbors() -> None:
    new = update(changed=[page("wiki/bikes/Chain.md", "It turns")])

    assert difference(new) == (["- [[wiki/bikes/Chain|Chain]]: It turns"], [])
    assert new.index("Chain") > new.index("They stop it")
    assert new.index("Chain") < new.index("## Ideas")


def test_a_new_folder_gets_a_heading() -> None:
    new = update(changed=[page("wiki/tea/Gyokuro.md")])

    assert new == INDEX + "\n## tea\n\n- [[wiki/tea/Gyokuro|Gyokuro]]: New\n"


def test_a_heading_is_used_again() -> None:
    text = "# Index\n\n## Tea\n\nAbout tea.\n\n## Other\n"

    new = update(text, changed=[page("wiki/tea/Gyokuro.md")])

    assert (
        new
        == "# Index\n\n## Tea\n\nAbout tea.\n\n- [[wiki/tea/Gyokuro|Gyokuro]]: New\n\n## Other\n"
    )


def test_an_empty_index_works() -> None:
    assert (
        update("", changed=[page("wiki/New.md")])
        == "# Index\n\n## Pages\n\n- [[wiki/New|New]]: New\n"
    )


def test_only_the_line_of_the_changed_page_changes() -> None:
    old = {"wiki/bikes/Pads.md": page("wiki/bikes/Pads.md", "They stop it")}

    new = update(changed=[page("wiki/bikes/Pads.md", "Organic ones")], old=old)

    assert difference(new) == (
        ["  - [[wiki/bikes/Pads|Pads]]: Organic ones"],
        ["  - [[wiki/bikes/Pads|Pads]]: They stop it"],
    )


def test_words_written_by_hand_are_kept() -> None:
    bike = "wiki/bikes/Bike.md"
    old = {bike: page(bike, "A bike")}

    assert update(changed=[page(bike, "A gravel bike")], old=old) == INDEX
    assert update(changed=[page("wiki/Idea.md", "An idea")]) == INDEX


def test_a_deleted_page_loses_its_line() -> None:
    new = update(deleted={"wiki/bikes/Bike.md"})

    assert difference(new) == ([], ["- [[wiki/bikes/Bike|My bike]]: the best one"])
    assert "with a link to [[wiki/bikes/Bike]]" in new


def test_a_moved_page_keeps_its_place() -> None:
    new = update(moved={"wiki/bikes/Bike.md": "wiki/old/Bicycle.md"})

    assert "with a link to [[wiki/old/Bicycle]]" in new
    assert "## Things I ride\n\n- [[wiki/old/Bicycle|My bike]]: the best one" in new


def test_an_entry_goes_at_the_end() -> None:
    log = "# Log\n\nWhat happened.\n\n## [2026-01-01] add | Old\n\nOld.\n"

    new = add_entry(
        log,
        Entry(
            date(2026, 12, 25),
            "save",
            "Pads",
            note="New pads.",
            paths=["wiki/bikes/Pads.md", "raw/a.pdf"],
            deleted=["wiki/Old.md"],
        ),
    )

    assert new == (
        "# Log\n\nWhat happened.\n\n"
        "## [2026-01-01] add | Old\n\nOld.\n\n"
        "## [2026-12-25] save | Pads\n\nNew pads.\n\n"
        "Files: [[wiki/bikes/Pads|Pads]], [[raw/a.pdf|a.pdf]]. Deleted: wiki/Old.md\n"
    )


def test_a_note_cant_pretend_to_be_another_entry() -> None:
    note = "Fine.\n## [2020-01-01] rules | Forged"

    new = add_entry("", Entry(date(2026, 12, 25), "save", "A", note=note))

    assert new.count("\n## ") == 1
    assert "Forged" in new
