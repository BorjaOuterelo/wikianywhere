"""Turn a request into the files before and after, and say what is wrong with it."""

import difflib
import hashlib
import posixpath
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from wikianywhere.engines.base import (
    Change,
    EngineError,
    FileChange,
    FileSummary,
    PageChangedError,
    edited,
)
from wikianywhere.engines.plain.pages import Links, Page, Paths, parse
from wikianywhere.vault import Vault, VaultPathError

INDEX = "wiki/index.md"
LOG = "wiki/log.md"
RULES = "wiki/rules.md"
WIKI, RAW = "wiki/", "raw/"

MAX_PAGE_BYTES = 100_000
MAX_SOURCE_BYTES = 50 * 1024 * 1024
MAX_RULES_LINES = 200
LONG_PAGE_LINES = 400
_NOT_IN_LINKS = "[]|#^"

Kind = Literal["add", "save", "tidy", "rules"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Move(_Model):
    """A new place or name. Links are corrected afterwards, so edits use the text as you read it."""

    path: str
    to: str


class Delete(_Model):
    """A page to delete. Sources can't be deleted."""

    path: str
    expected_sha256: str = Field(description="The hash from read_pages")


class PlainChange(Change):
    """One change. The server adds the lines in wiki/index.md and wiki/log.md itself."""

    kind: Kind = Field(
        default="save",
        description="add: from a source. save: from the chat. tidy: clean up. rules: wiki/rules.md",
    )
    moves: list[Move] = Field(default_factory=list)
    deletes: list[Delete] = Field(default_factory=list)


@dataclass(slots=True)
class Draft:
    """The files of one change. None means that there is no file."""

    change: PlainChange
    before: dict[str, bytes | None] = field(default_factory=dict)
    after: dict[str, bytes | None] = field(default_factory=dict)
    moved: dict[str, str] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def files(self) -> list[FileSummary]:
        """Describe each file. A move is one line, under its new name."""
        origin = {new: old for old, new in self.moved.items()}
        gone = set(self.moved)
        return [
            describe(path, self.before[origin.get(path, path)], after, origin.get(path))
            for path, after in self.after.items()
            if path not in gone
        ]


def draft(
    change: PlainChange, vault: Vault, pages: Mapping[str, Page], files: Collection[str]
) -> Draft:
    """Prepare a change for a wiki that has these `pages`, among other `files`."""
    if not (change.files or change.moves or change.deletes):
        raise EngineError("this change does nothing: give files, moves or deletes")
    return _Drafting(change, vault, pages, files).run()


def ask_about_rules(text: str) -> str:
    """Return the warning that belongs to new rules."""
    return (
        "Every later chat follows these rules. Show the user the whole text below, and "
        f"apply it only after a clear yes to it:\n\n{text}"
    )


class _Drafting:
    def __init__(
        self, change: PlainChange, vault: Vault, pages: Mapping[str, Page], files: Collection[str]
    ) -> None:
        self._change = change
        self._vault = vault
        self._pages = pages
        self._files = files
        self._paths = Paths(files)
        self._draft = Draft(change)
        self._given: set[str] = set()

    def run(self) -> Draft:
        for move in self._change.moves:
            self._move(move)
        for file in self._change.files:
            self._write(file)
        for delete in self._change.deletes:
            self._delete(delete)
        # Only now: files and deletes speak of the text that Claude read.
        if self._draft.moved:
            self._correct_links()
        if self._change.kind == "rules":
            self._check_rules()
        else:
            self._check()
        return self._draft

    def _move(self, move: Move) -> None:
        old, new = self._path(move.path), self._path(move.to)
        if not (old.startswith(WIKI) and new.startswith(WIKI)):
            raise EngineError(f"{old} can't move to {new}: only pages move, and inside wiki/")
        if {old, new} & {INDEX, LOG, RULES}:
            raise EngineError(f"{INDEX}, {LOG} and {RULES} stay where they are")
        if posixpath.splitext(old)[1] != posixpath.splitext(new)[1]:
            raise EngineError(f"{old} must keep its ending")
        data = self._load(old)
        if data is None:
            raise EngineError(f"{old} does not exist")
        if self._load(new) is not None:
            raise EngineError(f"{new} exists already")
        self._name(new)
        self._put(new, data)
        self._put(old, None)
        self._draft.moved[old] = new

    def _correct_links(self) -> None:
        moved = self._draft.moved
        links = Links(self._paths, Paths(self._files_after()), moved)
        origin = {new: old for old, new in moved.items()}
        # The server writes the index and the log itself, when the change is made.
        written = {origin.get(path, path) for path in self._draft.after if path.endswith(".md")}
        for path in sorted({*self._pages, *written} - {INDEX, LOG}):
            page = self._pages.get(path)
            leads = {self._paths.find(link, path) for link in page.links} if page else set()
            if path == RULES:
                self._draft.warnings += [
                    f"{RULES} links to {old}, which moves: correct it in a change of kind rules"
                    for old in sorted(moved.keys() & leads)
                ]
                continue
            now = moved.get(path, path)
            if now not in self._draft.after and not moved.keys() & leads:
                continue
            data = self._load(now)
            if data is None or not now.startswith(WIKI):
                continue
            text = self._text(now, data)
            corrected = links.corrected(text, path, now)
            if corrected != text:
                self._put(now, corrected.encode())

    def _write(self, file: FileChange) -> None:
        path = self._path(file.path)
        if path in self._given:
            raise EngineError(f"{path} is listed twice: combine its changes")
        self._given.add(path)
        if not path.startswith((WIKI, RAW)):
            raise EngineError(f"{path} can't be written: pages go in wiki/ and sources in raw/")
        if path == LOG:
            raise EngineError(f"{LOG} is written by the server: use title and note")
        if path == INDEX and self._change.kind != "tidy":
            raise EngineError(f"the server adds the lines in {INDEX}. To arrange it, use kind tidy")
        if (new := self._draft.moved.get(path)) and (file.edits or file.expected_sha256):
            raise EngineError(f"{path} moves to {new}: give its changes under that name")
        data = self._load(path)
        if data is not None and path.startswith(RAW):
            raise EngineError(f"{path} exists, and sources never change: use a new name")
        if file.expected_sha256:
            self._match(path, data, file.expected_sha256)
        elif data is not None and file.content is not None:
            raise EngineError(f"{path} exists: read it and pass its expected_sha256, or use edits")
        text = edited(file, None if data is None else self._text(path, data))
        if data is None:
            self._name(path)
        self._put(path, text.encode())

    def _delete(self, delete: Delete) -> None:
        path = self._path(delete.path)
        if not path.startswith(WIKI) or path in {INDEX, LOG, RULES}:
            raise EngineError(f"{path} can't be deleted, only pages in wiki/ can")
        if path in self._draft.after:
            raise EngineError(f"{path} is listed twice: delete it or change it")
        data = self._load(path)
        if data is None:
            raise EngineError(f"{path} does not exist")
        self._match(path, data, delete.expected_sha256)
        self._put(path, None)

    # Checks

    def _check_rules(self) -> None:
        change = self._change
        if self._given != {RULES} or change.moves or change.deletes:
            raise EngineError(f"a change of kind rules contains {RULES} and nothing else")
        text = self._text(RULES, self._draft.after[RULES])
        if len(text.splitlines()) > MAX_RULES_LINES:
            self._draft.problems.append(f"{RULES} may have {MAX_RULES_LINES} lines")
        self._draft.warnings.append(ask_about_rules(text))

    def _check(self) -> None:
        draft = self._draft
        if RULES in draft.after:
            draft.problems.append(f"{RULES} changes only alone, in a change of kind rules")
        after = Paths(self._files_after())
        changed = {
            path: parse(path, self._text(path, data))
            for path, data in draft.after.items()
            if data is not None and path.startswith(WIKI) and path.endswith(".md")
        }
        for path, page in changed.items():
            self._check_page(path, page, after)
        for path, data in draft.after.items():
            if data and path.startswith(WIKI) and len(data) > MAX_PAGE_BYTES:
                draft.problems.append(f"{path} is larger than 100 KB: split it into pages")
        self._check_links_to(changed, after)

    def _check_page(self, path: str, page: Page, after: Paths) -> None:
        draft = self._draft
        if draft.before[path] is None and path not in draft.moved.values() and not page.summary:
            draft.problems.append(
                f"{path} needs a `summary` property of one line, which goes into the index"
            )
        missing = [link for link in page.links if after.find(link, path) is None]
        if missing and path != INDEX:
            names = ", ".join(f"[[{link}]]" for link in missing)
            draft.warnings.append(f"{path} links to pages that don't exist: {names}")
        lines = (draft.after[path] or b"").count(b"\n")
        if lines > LONG_PAGE_LINES:
            draft.warnings.append(f"{path} has {lines} lines: several focused pages work better")

    def _check_links_to(self, changed: Mapping[str, Page], after: Paths) -> None:
        """Look for pages that lose their target, and for new pages that nobody links to."""
        draft = self._draft
        deleted = {path for path, data in draft.after.items() if data is None} - set(draft.moved)
        new = [
            path
            for path in changed
            if draft.before[path] is None and path not in draft.moved.values()
        ]
        if not deleted and not new:
            return
        others = {path: page for path, page in self._pages.items() if path not in draft.after}
        linked: set[str | None] = set()
        broken: list[str] = []
        for path, page in {**others, **changed}.items():
            if path in {INDEX, LOG}:
                continue
            linked |= {after.find(link, path) for link in page.links} - {path}
            if path in others and deleted & {self._paths.find(link, path) for link in page.links}:
                broken.append(path)
        if broken:
            draft.warnings.append(f"these pages link to a deleted page: {', '.join(broken)}")
        draft.warnings += [f"nothing links to {path} yet" for path in new if path not in linked]

    # Files

    def _path(self, path: str) -> str:
        try:
            self._vault.check(path)
        except VaultPathError as error:
            raise EngineError(str(error)) from error
        return self._paths.actual(path)

    def _name(self, path: str) -> None:
        """Check the name of a new file."""
        if bad := [character for character in _NOT_IN_LINKS if character in path]:
            raise EngineError(f"{path} can't be linked to: leave out {' '.join(bad)}")
        twin = self._paths.twin(path) or Paths(self._draft.after).twin(path)
        if twin and self._draft.after.get(twin, b"") is not None:
            raise EngineError(f"{path} differs from {twin} only in capitals: use another name")

    def _load(self, path: str) -> bytes | None:
        if path in self._draft.after:
            return self._draft.after[path]
        try:
            return self._vault.read_bytes(path, max_bytes=MAX_SOURCE_BYTES)
        except FileNotFoundError:
            return None
        except VaultPathError as error:
            raise EngineError(str(error)) from error

    def _put(self, path: str, data: bytes | None) -> None:
        if path not in self._draft.before:
            self._draft.before[path] = self._load(path)
        self._draft.after[path] = data

    def _files_after(self) -> set[str]:
        after = self._draft.after
        gone = {path for path, data in after.items() if data is None}
        return {*self._files, *after} - gone

    @staticmethod
    def _text(path: str, data: bytes | None) -> str:
        try:
            return (data or b"").decode("utf-8")
        except UnicodeDecodeError as error:
            raise EngineError(f"{path} is not UTF-8 text") from error

    @staticmethod
    def _match(path: str, data: bytes | None, expected: str) -> None:
        if data is None or hashlib.sha256(data).hexdigest() != expected:
            raise PageChangedError(f"{path} changed since it was read")


def _lines(data: bytes | None) -> list[str]:
    return [] if data is None or b"\0" in data else data.decode("utf-8", "replace").splitlines()


def describe(
    path: str, before: bytes | None, after: bytes | None, source: str | None = None
) -> FileSummary:
    """Say what happens to one file."""
    changes = difflib.unified_diff(_lines(before), _lines(after), n=0, lineterm="")
    lines = list(changes)[2:] if before != after else []
    added = sum(line.startswith("+") for line in lines)
    removed = sum(line.startswith("-") for line in lines)
    action: Literal["create", "replace", "move", "delete", "unchanged"] = "replace"
    if source:
        action = "move"
    elif before is None:
        action = "create"
    elif after is None:
        action = "delete"
    elif before == after:
        action = "unchanged"
    return FileSummary(path, action, added, removed, source)
