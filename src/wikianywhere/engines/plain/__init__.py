"""Our own engine: plain Markdown, one safe write for each change, and SQLite for search.

It follows Karpathy's LLM wiki and what Anthropic publishes about wikis for agents. See
docs/proposals/2026-12-25-engines.md.
"""

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from wikianywhere.engines.base import (
    Change,
    Engine,
    EngineError,
    Finding,
    Found,
    Overview,
    PageChangedError,
    Plan,
    Receipt,
    new_change_id,
)
from wikianywhere.engines.plain.bookkeeping import Entry, PageChanges, add_entry, update_index
from wikianywhere.engines.plain.draft import (
    INDEX,
    LOG,
    MAX_SOURCE_BYTES,
    RULES,
    WIKI,
    Draft,
    PlainChange,
    ask_about_rules,
    describe,
    draft,
)
from wikianywhere.engines.plain.health import find_problems
from wikianywhere.engines.plain.index import SearchIndex
from wikianywhere.engines.plain.journal import Journal, Step
from wikianywhere.engines.plain.pages import Page, Paths, parse
from wikianywhere.vault import Vault, VaultPathError

RECENT = 10
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_DEFAULT_RULES = Path(__file__).with_name("rules.md")

logger = logging.getLogger("wikianywhere.plain")


@dataclass(frozen=True, slots=True)
class _Work:
    """What `apply` needs to know about a plan."""

    kind: str
    title: str
    draft: Draft
    note: str = ""
    old_index: Step | None = None
    """For an undo: the index before and after the change that is taken back."""


class PlainEngine(Engine):
    """A wiki of Markdown pages that Claude writes, with sources that nobody changes."""

    api = 1
    change = PlainChange

    def __init__(self, wiki: Path, state: Path) -> None:
        """Keep the pages in `wiki`, and the history and the search index in `state`."""
        super().__init__(wiki, state)
        self.vault = Vault(wiki, folders=self.folders, max_bytes=MAX_SOURCE_BYTES)
        self._journal = Journal(wiki, state)
        self._index = SearchIndex(wiki, state)
        self._left_alone: list[str] = []

    def create(self) -> bool:
        """Make the folders, the rules, the index and the log. Notes of your own are a wiki too."""
        pages = self.wiki / WIKI
        if pages.is_dir() and any(pages.iterdir()):
            return False
        for folder in self.folders:
            (self.wiki / folder).mkdir(parents=True, exist_ok=True)
        (self.wiki / INDEX).write_text("# Index\n", "utf-8")
        (self.wiki / LOG).write_text("# Log\n", "utf-8")
        (self.wiki / RULES).write_text(_DEFAULT_RULES.read_text("utf-8"), "utf-8")
        return True

    def open(self) -> Overview:
        """Return the rules, the index and what happened lately."""
        notes: list[str] = []
        if not (self.wiki / WIKI).is_dir():
            notes.append("There is no wiki in this folder yet")
        if self._left_alone:
            notes.append(
                "A save was interrupted. These files were edited before it could be finished, "
                f"so they were left alone: {', '.join(self._left_alone)}"
            )
        rules, index, log = (self._text(path, notes) for path in (RULES, INDEX, LOG))
        return Overview(
            rules=rules or _DEFAULT_RULES.read_text("utf-8"),
            index=index,
            recent=_latest(log),
            changes=self._journal.past(RECENT),
            notes=notes,
        )

    def search(self, query: str, limit: int) -> Found:
        """Find passages by their words."""
        return self._index.search(query, limit)

    def check(self) -> list[Finding]:
        """Find problems in links, names, summaries and sources."""
        files, pages = self._index.files(), self._index.pages()
        unreadable = self._index.unreadable()
        readable = {path: page for path, page in pages.items() if path not in unreadable}
        return [
            *(Finding("unreadable", path, "it is not text in UTF-8") for path in unreadable),
            *(
                Finding("sync-conflict", path, "the same page was edited in two places")
                for path in self._index.conflicts()
            ),
            *(Finding("unreadable", path, why) for path, why in self._index.skipped().items()),
            *find_problems(readable, files),
        ]

    def plan(self, change: Change) -> Plan:
        """Prepare a change and say what is wrong with it."""
        if not isinstance(change, PlainChange):
            change = PlainChange(**change.model_dump())
        files = self._index.files()
        made = draft(change, self.vault, self._index.pages(), files)
        return Plan(
            new_change_id(change.title),
            made.files(),
            made.problems,
            made.warnings,
            _Work(change.kind, change.title, made, change.note),
        )

    def apply(self, plan: Plan) -> Receipt:
        """Write the planned files, a line in the index and an entry in the log together."""
        work: _Work = plan.payload
        receipt = self._journal.write(plan.change_id, work.title, lambda: self._steps(work))
        self._journal.settle_soon()
        return receipt

    def undo(self, change_id: str | None) -> Plan:
        """Plan the opposite of a change, unless its files have changed since."""
        change, steps = self._journal.steps(change_id)
        made = Draft(PlainChange(title=change.title))
        old_index = next((step for step in steps if step.path == INDEX), None)
        changed: list[str] = []
        for step in steps:
            if step.path in {INDEX, LOG}:
                continue
            if self._read(step.path) != step.after:
                changed.append(step.path)
            made.before[step.path], made.after[step.path] = step.after, step.before
        if old_index and not made.after and self._read(INDEX) != old_index.after:
            changed.append(INDEX)
        if changed:
            raise EngineError(
                f"{change.change_id} can't be undone, because these files changed since: "
                f"{', '.join(changed)}. Read them and make a normal change instead"
            )
        if RULES in made.after:
            made.warnings.append(ask_about_rules((made.after[RULES] or b"").decode()))
        files = made.files()
        if not files and old_index:
            files = [describe(INDEX, old_index.after, old_index.before)]
        title = f"Undo: {change.title}"
        work = _Work("undo", title, made, old_index=old_index)
        return Plan(new_change_id(f"undo {change.title}"), files, [], made.warnings, work)

    def warm(self) -> None:
        """Finish what an interruption left, and read the pages that changed."""
        try:
            self._left_alone = self._journal.recover()
            self._index.refresh()
        except EngineError as error:
            logger.warning("%s", error)

    def close(self) -> None:
        """Let the disk confirm the last changes, so that the next start has nothing to finish."""
        self._journal.close()
        self._index.close()

    def _steps(self, work: _Work) -> Sequence[Step]:
        """Complete a change with the index and the log as they are now."""
        made = work.draft
        steps = [
            Step(path, made.before[path], after)
            for path, after in made.after.items()
            if path != INDEX and after != made.before[path]
        ]
        index, log = self._read(INDEX), self._read(LOG)
        if INDEX in made.after and index != made.before[INDEX]:
            raise PageChangedError(f"{INDEX} changed since the preview")
        gone = [
            path for path, data in made.after.items() if data is None and path not in made.moved
        ]
        if work.old_index and work.old_index.after == index:
            new_index = work.old_index.before
        else:
            new_index = self._with_pages(made.after.get(INDEX, index), made, gone)
        if new_index != index:
            steps.append(Step(INDEX, index, new_index))
        entry = Entry(
            datetime.now(UTC).date(),
            work.kind,
            work.title,
            work.note,
            [path for path, data in made.after.items() if data is not None],
            gone,
        )
        steps.append(Step(LOG, log, add_entry(_decoded(LOG, log), entry).encode()))
        return steps

    def _with_pages(self, index: bytes | None, made: Draft, gone: Sequence[str]) -> bytes | None:
        origin = {new: old for old, new in made.moved.items()}
        changed: list[Page] = []
        old: dict[str, Page] = {}
        for path, data in made.after.items():
            special = path in {INDEX, LOG, RULES}
            if data is None or special or not (path.startswith(WIKI) and path.endswith(".md")):
                continue
            changed.append(parse(path, _decoded(path, data)))
            if before := made.before[origin.get(path, path)]:
                old[path] = parse(path, before.decode("utf-8", "replace"))
        if not changed and not gone and not made.moved:
            return index
        files = set(self._index.files())
        after = {*files, *made.after} - {*gone, *made.moved}
        changes = PageChanges(changed, old, made.moved, gone)
        text = _decoded(INDEX, index)
        return update_index(text, changes, Paths({*files, *gone}), Paths(after)).encode()

    def _read(self, path: str) -> bytes | None:
        try:
            return self.vault.read_bytes(path, max_bytes=MAX_SOURCE_BYTES)
        except FileNotFoundError:
            return None
        except VaultPathError as error:
            raise EngineError(str(error)) from error

    def _text(self, path: str, notes: list[str]) -> str:
        try:
            return _decoded(path, self._read(path))
        except EngineError as error:
            notes.append(f"{path} can't be read: {error}")
            return ""


def _decoded(path: str, data: bytes | None) -> str:
    try:
        return (data or b"").decode("utf-8")
    except UnicodeDecodeError as error:
        raise EngineError(f"{path} is not UTF-8 text") from error


def _latest(log: str) -> str:
    entries = re.split(r"(?m)^(?=## )", log)[1:]
    # Our log grows at the end. One that began elsewhere may start with the newest, so the dates
    # decide. A chat reads the newest first, in case the rest is cut.
    entries.sort(key=lambda entry: found[0] if (found := _DATE.search(entry[:40])) else "")
    return "\n\n".join(entry.strip() for entry in reversed(entries[-RECENT:]))
