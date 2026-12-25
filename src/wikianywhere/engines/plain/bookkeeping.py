"""Keep wiki/index.md and wiki/log.md, so that Claude doesn't have to.

Both files stay the owner's: only the lines of pages that changed are touched.
"""

import posixpath
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

from wikianywhere.engines.plain.draft import INDEX
from wikianywhere.engines.plain.pages import Links, Page, Paths, links_in, name_of

MAX_LOGGED_FILES = 20
_ITEM = re.compile(r"\s*[-*+] ")
_HEADING = re.compile(r"#{1,6}\s+(?P<text>.+?)\s*$")
_OURS = re.compile(r"(?P<link>\s*[-*+] \[\[[^\[\]]+\]\])(?:: (?P<summary>.*))?$")


@dataclass(frozen=True, slots=True)
class PageChanges:
    """Which pages one change touched."""

    changed: Sequence[Page] = ()
    old: Mapping[str, Page] = field(default_factory=dict)
    moved: Mapping[str, str] = field(default_factory=dict)
    deleted: Collection[str] = ()


@dataclass(frozen=True, slots=True)
class Entry:
    """One entry in the log."""

    day: date
    kind: str
    title: str
    note: str = ""
    paths: Sequence[str] = ()
    deleted: Sequence[str] = ()


def update_index(text: str, changes: PageChanges, before: Paths, after: Paths) -> str:
    """Correct the lines of pages that changed, and add the missing ones."""
    if changes.moved:
        text = Links(before, after, changes.moved).corrected(text, INDEX, INDEX)
    lines = (text or "# Index\n").rstrip("\n").split("\n")
    if changes.deleted:
        lines = [line for line in lines if _page_of(line, before) not in changes.deleted]
    for page in changes.changed:
        places = [_page_of(line, after) for line in lines]
        if page.path in places:
            at = places.index(page.path)
            lines[at] = _corrected(lines[at], page, changes.old.get(page.path))
        else:
            _insert(lines, places, page)
    return "\n".join(lines) + "\n"


def add_entry(log: str, entry: Entry) -> str:
    """Put one entry above the others, below the introduction."""
    body = [re.sub(r"(?m)^(\s*)#", r"\1\\#", entry.note.strip())]
    names = [f"[[{path.removesuffix('.md')}|{name_of(path)}]]" for path in entry.paths]
    if names:
        more = f" and {len(names) - MAX_LOGGED_FILES} more" if len(names) > MAX_LOGGED_FILES else ""
        body.append(f"Files: {', '.join(names[:MAX_LOGGED_FILES])}{more}.")
    if entry.deleted:
        gone = f"Deleted: {', '.join(entry.deleted)}"
        body = [*body[:-1], f"{body[-1]} {gone}"] if names else [*body, gone]
    elif names:
        body[-1] = body[-1].removesuffix(".")
    heading = f"## [{entry.day.isoformat()}] {entry.kind} | {entry.title}"
    text = "\n\n".join([heading, *filter(None, body)])
    lines = (log or "# Log\n").splitlines(keepends=True)
    first = next((n for n, line in enumerate(lines) if line.startswith("## ")), len(lines))
    start = "".join(lines[:first]).rstrip("\n")
    rest = "".join(lines[first:])
    return f"{start}\n\n{text}\n" + (f"\n{rest}" if rest else "")


def _page_of(line: str, paths: Paths) -> str | None:
    """Return the page that a list item is about: the first one it links to."""
    if not _ITEM.match(line):
        return None
    link = next(iter(links_in(line)), None)
    return paths.find(link, INDEX) if link else None


def _corrected(line: str, page: Page, old: Page | None) -> str:
    """Follow the page's summary, unless the owner wrote other words."""
    ours = _OURS.match(line)
    if not ours or not page.summary or old is None or ours["summary"] != old.summary:
        return line
    return f"{ours['link']}: {page.summary}"


def _insert(lines: list[str], places: Sequence[str | None], page: Page) -> None:
    whole = page.path.removesuffix(".md")
    line = f"- [[{whole}|{_label(page.title)}]]" + (f": {page.summary}" if page.summary else "")
    folder = posixpath.dirname(page.path)
    near = [n for n, path in enumerate(places) if path and posixpath.dirname(path) == folder]
    if near:
        lines.insert(near[-1] + 1, line)
        return
    heading = folder.removeprefix("wiki").strip("/") or "Pages"
    for number, text in enumerate(lines):
        found = _HEADING.match(text)
        if found and found["text"].casefold() == heading.casefold():
            following = range(number + 1, len(lines))
            end = next((n for n in following if _HEADING.match(lines[n])), len(lines))
            while end > number + 1 and not lines[end - 1].strip():
                end -= 1
            blank = [] if _ITEM.match(lines[end - 1]) else [""]
            lines[end:end] = [*blank, line]
            return
    lines += ["", f"## {heading}", "", line]


def _label(title: str) -> str:
    return re.sub(r"[\[\]|]", " ", title).strip()
