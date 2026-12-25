"""Read titles, summaries, sections and links, the way Obsidian understands them."""

import posixpath
import re
import unicodedata
from bisect import bisect_right
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass
from urllib.parse import quote, unquote

_PROPERTY = re.compile(r"(?P<name>[\w-]+):(?:\s+(?P<value>.*))?$")
_HEADING = re.compile(r"(?P<level>#{1,6})\s+(?P<text>\S.*)")
_QUOTED = re.compile(r"([\"'])(?P<text>.*)\1")
_FENCE = re.compile(r"\s{0,3}(?P<mark>`{3,}|~{3,})")
_MARKS = re.compile(r"`+")
_LINK = re.compile(
    r"\[\[(?P<wiki>[^\[\]|#^\n\\]+)(?=[\]|#^\\])|\]\((?P<open><?)(?P<file>[^()<>\n#]+)(?=[>)#])"
)
_WEB = re.compile(r"[a-z][a-z0-9+.-]*:", re.I)


@dataclass(frozen=True, slots=True)
class Page:
    """What a page says about itself."""

    path: str
    title: str
    summary: str | None = None
    aliases: tuple[str, ...] = ()
    links: tuple[str, ...] = ()
    size: int = 0
    lines: int = 0
    sections: tuple[tuple[str, str], ...] = ()


def parse(path: str, text: str) -> Page:
    """Read one page. What is broken counts as missing."""
    properties, body = _split(text)
    sections = tuple(_sections(body))
    headings = (heading for heading, _ in sections if heading)
    title = _first(properties.get("title")) or next(headings, None) or name_of(path)
    aliases = properties.get("aliases", properties.get("alias", []))
    return Page(
        path=path,
        title=title,
        summary=_first(properties.get("summary")),
        aliases=tuple(alias for alias in aliases if alias),
        links=tuple(dict.fromkeys(links_in(text))),
        size=len(text.encode()),
        lines=text.count("\n"),
        sections=sections,
    )


def links_in(text: str) -> list[str]:
    """Return what each link in `text` leads to."""
    return [target for _, _, target, _ in _links(text)]


def name_of(path: str) -> str:
    """Return the name of a page without its folder and ending."""
    return posixpath.basename(path).removesuffix(".md")


def same_spelling(text: str) -> str:
    """Return a form in which ways to write an accent don't matter."""
    return unicodedata.normalize("NFC", text)


def same(text: str) -> str:
    """Return a form in which capitals and ways to write an accent don't matter."""
    return unicodedata.normalize("NFC", text).casefold()


class Paths:
    """The files of a wiki, found by the links that lead to them."""

    def __init__(self, paths: Collection[str]) -> None:
        """Know `paths`, which start at the wiki's folder."""
        self._exact = {same_spelling(path): path for path in paths}
        self._folders: dict[str, str] = {}
        waiting = {posixpath.dirname(path) for path in paths}
        while waiting:
            folder = waiting.pop()
            if folder and self._folders.setdefault(same_spelling(folder), folder) == folder:
                waiting.add(posixpath.dirname(folder))
        self._by_name: dict[str, list[tuple[str, str]]] = {}
        # A link that fits several files means the one that is least deep, as in Obsidian.
        for path in sorted(paths, key=lambda path: (path.count("/"), path)):
            whole = same(path)
            self._by_name.setdefault(posixpath.basename(whole), []).append((whole, path))

    def find(self, link: str, source: str = "") -> str | None:
        """Return the file that `link` means on the page `source`."""
        wanted = same(link.strip())
        if source and (found := self.near(link, source)):
            return found
        wanted = posixpath.normpath(wanted.lstrip("/"))
        for ending in ("", ".md"):
            for whole, path in self._by_name.get(posixpath.basename(wanted) + ending, []):
                if f"/{whole}".endswith(f"/{wanted}{ending}"):
                    return path
        return None

    def near(self, link: str, source: str) -> str | None:
        """Return the file that `link` means if it starts at the folder of `source`."""
        start = posixpath.dirname(same(source))
        return self._whole(posixpath.normpath(posixpath.join(start, same(link.strip()))))

    def actual(self, path: str) -> str:
        """Return `path` as the disk spells it. A Mac may store accents in another form."""
        if found := self._exact.get(same_spelling(path)):
            return found
        folder, _, name = path.rpartition("/")
        return f"{self._folder(folder)}/{name}" if folder else path

    def _folder(self, folder: str) -> str:
        if found := self._folders.get(same_spelling(folder)):
            return found
        above, _, name = folder.rpartition("/")
        return f"{self._folder(above)}/{name}" if above else folder

    def twin(self, path: str) -> str | None:
        """Return another file whose name differs only in capitals."""
        named = self._by_name.get(posixpath.basename(same(path)), [])
        return next((p for whole, p in named if whole == same(path) and p != path), None)

    def _whole(self, wanted: str) -> str | None:
        for ending in ("", ".md"):
            for whole, path in self._by_name.get(posixpath.basename(wanted) + ending, []):
                if whole == wanted + ending:
                    return path
        return None


class Links:
    """Corrects links after files moved."""

    def __init__(self, before: Paths, after: Paths, moved: Mapping[str, str]) -> None:
        """Know which file is now where."""
        self._before = before
        self._after = after
        self._moved = moved

    def corrected(self, text: str, source: str, new_source: str) -> str:
        """Return the text of a page, which may have moved itself, with links that work."""
        parts: list[str] = []
        end = 0
        for start, stop, target, is_wiki in _links(text):
            old = self._before.find(target, source)
            if old is None:
                continue
            new = self._moved.get(old, old)
            works = self._after.find(target, new_source) == new
            # Outside of Obsidian, a normal link works only from its own folder.
            if not is_wiki and self._before.near(target, source) == old:
                works = self._after.near(target, new_source) == new
            if works and new == old:
                continue
            parts += [text[end:start], self._written(target, new, new_source, is_wiki=is_wiki)]
            end = stop
        return "".join([*parts, text[end:]])

    def _written(self, target: str, new: str, source: str, *, is_wiki: bool) -> str:
        if not is_wiki:
            return quote(posixpath.relpath(new, posixpath.dirname(source)), safe="/.-_~()'!,")
        whole = new if target.endswith(".md") else new.removesuffix(".md")
        short = posixpath.basename(whole)
        fits = "/" not in target and self._after.find(short, source) == new
        return short if fits else whole


def _links(text: str) -> Iterator[tuple[int, int, str, bool]]:
    """Yield where each link's target starts and stops, the target, and if it is a [[link]]."""
    code = _Spans(_code(text))
    for match in _LINK.finditer(text):
        if match.start() in code:
            continue
        is_wiki = match["wiki"] is not None
        name = "wiki" if is_wiki else "file"
        target = match[name].strip() if is_wiki else unquote(match[name].split(' "')[0].strip())
        if target and not _WEB.match(target):
            start = match.start(name)
            length = len(match[name] if is_wiki else match[name].split(' "')[0].rstrip())
            yield start, start + length, target, is_wiki


class _Spans:
    """Parts of a text, in order and apart. Finding a place takes the same time in any page."""

    def __init__(self, spans: list[tuple[int, int]]) -> None:
        self._starts = [start for start, _ in spans]
        self._stops = [stop for _, stop in spans]

    def __contains__(self, place: int) -> bool:
        before = bisect_right(self._starts, place) - 1
        return before >= 0 and place < self._stops[before]


def _inline_code(line: str) -> Iterator[tuple[int, int]]:
    """Yield the parts between two equally long rows of backticks."""
    marks = [(mark.start(), mark.end()) for mark in _MARKS.finditer(line)]
    following: dict[int, int] = {}
    closing: list[int | None] = [None] * len(marks)
    for number in range(len(marks) - 1, -1, -1):
        start, end = marks[number]
        closing[number] = following.get(end - start)
        following[end - start] = number
    number = 0
    while number < len(marks):
        close = closing[number]
        if close is not None:
            yield marks[number][0], marks[close][1]
            number = close
        number += 1


def _code(text: str) -> list[tuple[int, int]]:
    """Return the parts of a page that are code, where a link is only text."""
    spans: list[tuple[int, int]] = []
    fence: str | None = None
    start = at = 0
    for line in text.splitlines(keepends=True):
        mark = _FENCE.match(line)
        if fence is None and mark:
            fence, start = mark["mark"], at
        elif fence is None:
            spans += [(at + first, at + last) for first, last in _inline_code(line)]
        elif mark and mark["mark"].startswith(fence):
            spans.append((start, at + len(line)))
            fence = None
        at += len(line)
    if fence is not None:
        spans.append((start, at))
    return spans


def _sections(body: str) -> Iterator[tuple[str, str]]:
    """Yield each heading, with the ones above it, and the text below it."""
    fenced = _Spans([(start, stop) for start, stop in _code(body) if "\n" in body[start:stop]])
    above: list[tuple[int, str]] = []
    lines: list[str] = []
    at = 0
    for line in body.splitlines(keepends=True):
        found = _HEADING.match(line.rstrip("\n"))
        if found and at not in fenced:
            if above or "".join(lines).strip():
                yield " > ".join(text for _, text in above), "".join(lines)
            level = len(found["level"])
            above = [
                *((n, text) for n, text in above if n < level),
                (level, _heading(found["text"])),
            ]
            lines = []
        else:
            lines.append(line)
        at += len(line)
    if above or "".join(lines).strip():
        yield " > ".join(text for _, text in above), "".join(lines)


def _heading(text: str) -> str:
    """Leave out the marks that may also end a heading."""
    return text.rstrip().rstrip("#").rstrip() or text.strip()


def _split(text: str) -> tuple[dict[str, list[str]], str]:
    """Separate the properties from the rest. Read only names, plain values and lists."""
    if not text.startswith("---\n"):
        return {}, text
    head, end, body = text[4:].partition("\n---")
    if text.startswith("---\n---"):
        head, end, body = "", "---", text[7:]
    if not end:
        return {}, text
    properties: dict[str, list[str]] = {}
    name = ""
    for line in head.splitlines():
        if found := _PROPERTY.match(line):
            name = found["name"].lower()
            properties[name] = _values(found["value"] or "")
        elif name and line.lstrip().startswith("- "):
            properties[name].append(_plain(line.lstrip()[2:]))
    return properties, body.partition("\n")[2]


def _values(value: str) -> list[str]:
    value = value.strip()
    if value.startswith("[") and value.endswith("]"):
        return [_plain(item) for item in value[1:-1].split(",") if item.strip()]
    return [_plain(value)] if value and value != "[" else []


def _plain(value: str) -> str:
    quoted = _QUOTED.fullmatch(value.strip())
    return quoted["text"] if quoted else value.strip()


def _first(values: list[str] | None) -> str | None:
    return " ".join(values[0].split()) or None if values else None
