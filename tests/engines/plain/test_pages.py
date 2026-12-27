"""Read what Obsidian and Claude write in a page."""

import time
import unicodedata

import pytest

from wikianywhere.engines.plain.pages import Links, Paths, links_in, parse

PAGE = """\
---
title: "Brake pads"
summary: What to buy: sintered or organic
aliases:
  - pads
  - 'pastillas'
tags: [bikes, parts]
---

Before any heading, see [[Bike]].

# Brake pads

Use [[Bike|the bike]], [[Shops#Madrid]], ![[pads.png]] and [a shop](shops/Near%20home.md#x).
Not `[[Code]]`, nor [the web](https://example.com/a.md) or [mail](mailto:a@b.c).

```text
[[Fenced]]
# Not a heading
```

## Prices

20 euros.
"""


def test_a_page_is_read() -> None:
    page = parse("wiki/Brake pads.md", PAGE)

    assert page.title == "Brake pads"
    assert page.summary == "What to buy: sintered or organic"
    assert page.aliases == ("pads", "pastillas")
    assert page.links == ("Bike", "Shops", "pads.png", "shops/Near home.md")
    assert [heading for heading, _ in page.sections] == ["", "Brake pads", "Brake pads > Prices"]
    assert "# Not a heading" in page.sections[1][1]
    assert page.sections[2][1].strip() == "20 euros."
    assert "summary" not in page.sections[0][1]


@pytest.mark.parametrize("text", [PAGE, "---\n---\n\n# Empty\n"], ids=["properties", "empty"])
def test_a_page_with_windows_line_ends_reads_the_same(text: str) -> None:
    page = parse("wiki/Brake pads.md", text)
    windows = parse("wiki/Brake pads.md", text.replace("\n", "\r\n"))

    assert (windows.title, windows.summary) == (page.title, page.summary)
    assert (windows.aliases, windows.links) == (page.aliases, page.links)
    assert [(heading, " ".join(body.split())) for heading, body in windows.sections] == [
        (heading, " ".join(body.split())) for heading, body in page.sections
    ]


@pytest.mark.parametrize(
    ("text", "title"),
    [
        ("# A heading\n", "A heading"),
        ("No heading", "File name"),
        ("---\nbroken: [\n---\n\ntext", "File name"),
        ("---\nnever closed\n\n# T\n", "T"),
        ("", "File name"),
        ("---\ntitle:\n---\n", "File name"),
    ],
)
def test_what_is_missing_or_broken_never_fails(text: str, title: str) -> None:
    page = parse("wiki/File name.md", text)

    assert page.title == title
    assert page.summary is None


def test_aliases_can_be_one_line() -> None:
    assert parse("a.md", "---\naliases: [a, 'b c']\n---\n").aliases == ("a", "b c")
    assert parse("a.md", "---\naliases: a\n---\n").aliases == ("a",)
    assert parse("a.md", "---\naliases: []\n---\n").aliases == ()


FILES = ["wiki/bikes/Bike.md", "wiki/Shops.md", "wiki/old/Shops.md", "raw/a.pdf", "wiki/img/a.png"]


@pytest.mark.parametrize(
    ("link", "source", "path"),
    [
        ("Bike", "", "wiki/bikes/Bike.md"),
        ("bike", "", "wiki/bikes/Bike.md"),
        ("bikes/Bike", "", "wiki/bikes/Bike.md"),
        ("wiki/bikes/Bike", "", "wiki/bikes/Bike.md"),
        ("wiki/bikes/Bike.md", "", "wiki/bikes/Bike.md"),
        ("Shops", "", "wiki/Shops.md"),
        ("old/Shops", "", "wiki/old/Shops.md"),
        ("Shops.md", "wiki/old/x.md", "wiki/old/Shops.md"),
        ("../bikes/Bike.md", "wiki/old/x.md", "wiki/bikes/Bike.md"),
        ("a.pdf", "", "raw/a.pdf"),
        ("a.png", "", "wiki/img/a.png"),
        ("Nope", "", None),
        ("ike", "", None),
        ("../../../etc/passwd", "wiki/x.md", None),
    ],
)
def test_a_link_leads_to_a_file(link: str, source: str, path: str | None) -> None:
    assert Paths(FILES).find(link, source) == path


def test_accents_match_in_both_unicode_forms() -> None:
    mac = unicodedata.normalize("NFD", "wiki/Cámara.md")

    assert mac != "wiki/Cámara.md"
    assert Paths([mac]).find("cámara") == mac
    assert (
        Paths(["wiki/Cámara.md"]).find(unicodedata.normalize("NFD", "Cámara")) == "wiki/Cámara.md"
    )
    assert Paths([mac]).actual("wiki/Cámara.md") == mac
    assert Paths([mac]).actual("wiki/New.md") == "wiki/New.md"


def moved(text: str, old: str, new: str, source: str = "wiki/Page.md") -> str:
    before = Paths([*FILES, source])
    after = Paths([new if path == old else path for path in [*FILES, source]])
    target = new if source == old else source
    return Links(before, after, {old: new}).corrected(text, source, target)


@pytest.mark.parametrize(
    ("text", "result"),
    [
        ("[[Bike]]", "[[Cycle]]"),
        ("[[bike|mine]]", "[[Cycle|mine]]"),
        ("[[Bike#Wheels]] and ![[Bike]]", "[[Cycle#Wheels]] and ![[Cycle]]"),
        ("[[wiki/bikes/Bike]]", "[[wiki/two wheels/Cycle]]"),
        ("[[bikes/Bike.md]]", "[[wiki/two wheels/Cycle.md]]"),
        ("[x](bikes/Bike.md#a)", "[x](two%20wheels/Cycle.md#a)"),
        (r"| [[Bike\|mine]] |", r"| [[Cycle\|mine]] |"),
        ("[[Shops]] `[[Bike]]`", "[[Shops]] `[[Bike]]`"),
        ("```\n[[Bike]]\n```\n", "```\n[[Bike]]\n```\n"),
        ("[Bike](https://a.b/Bike.md)", "[Bike](https://a.b/Bike.md)"),
    ],
)
def test_a_move_corrects_links(text: str, result: str) -> None:
    assert moved(text, "wiki/bikes/Bike.md", "wiki/two wheels/Cycle.md") == result


def test_a_name_that_two_pages_share_gets_its_folder() -> None:
    assert moved("[[Bike]]", "wiki/bikes/Bike.md", "wiki/x/Shops.md") == "[[wiki/x/Shops]]"


def test_a_page_that_moves_keeps_its_own_links() -> None:
    text = "[[Shops]] [b](bikes/Bike.md) [me](Page.md)"

    result = moved(text, "wiki/Page.md", "wiki/deep/er/Page.md")

    assert result == "[[Shops]] [b](../../bikes/Bike.md) [me](Page.md)"


def test_a_link_is_kept_if_another_page_takes_over_its_name() -> None:
    """`[[Shops]]` means wiki/Shops.md. After the move, the bare name would mean the old one."""
    assert moved("[[Shops]]", "wiki/Shops.md", "wiki/a/b/c/Shops.md") == "[[wiki/a/b/c/Shops]]"


@pytest.mark.parametrize(
    "text",
    [
        "`a` [[b]]\n" * 40_000,
        "# " + " " * 200_000 + "x",
        "# x" + " " * 200_000 + "y",
        "`" * 200_000 + " [[b]]",
        " ".join("`" * n for n in range(1, 900)) + " [[b]]",
        "```\nx\n```\n# h\n" * 20_000,
    ],
    ids=["spans", "spaces", "gap", "ticks", "unclosed", "fences"],
)
def test_no_page_takes_long_to_read(text: str) -> None:
    start = time.perf_counter()

    parse("raw/large.md", text)

    assert time.perf_counter() - start < 2


@pytest.mark.parametrize(
    ("line", "links"),
    [
        ("`[[a]]` [[b]]", ["b"]),
        ("``[[a]] ` [[b]]`` [[c]]", ["c"]),
        ("` [[a]] `` [[b]]", ["a", "b"]),
        ("`` ` `` [[a]] `x`", ["a"]),
    ],
)
def test_code_ends_with_as_many_marks_as_it_began(line: str, links: list[str]) -> None:
    assert links_in(line) == links


def test_a_new_page_goes_into_the_folder_as_the_disk_spells_it() -> None:
    folder = unicodedata.normalize("NFD", "wiki/Cámara")

    paths = Paths([f"{folder}/sub/Uno.md"])

    assert paths.actual("wiki/Cámara/Dos.md") == f"{folder}/Dos.md"
    assert paths.actual("wiki/Cámara/new/Dos.md") == f"{folder}/new/Dos.md"
    assert paths.actual("wiki/Other/Dos.md") == "wiki/Other/Dos.md"
