"""Run claude-obsidian as an engine."""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field

from wikianywhere.engines.base import (
    Change,
    Engine,
    EngineError,
    Finding,
    Found,
    Overview,
    Plan,
    Receipt,
    Tool,
)
from wikianywhere.engines.claude_obsidian.changes import ChangeRequest, Changes, Mode
from wikianywhere.engines.claude_obsidian.core import Core
from wikianywhere.engines.claude_obsidian.search import REFRESH_DELAY_SECONDS, Search
from wikianywhere.vault import Vault, VaultPathError

MARKER = ".claude-obsidian.json"
RAW = ".raw"
# Where an item of a health report says which page it is about.
_PLACES = ("path", "source", "page", "file")


@dataclass(frozen=True)
class LintReport:
    """The core's findings, without the empty categories."""

    issues: int
    findings: dict[str, list[Any]]


class ClaudeObsidianEngine(Engine):
    """Every operation runs in the vendored claude-obsidian, which validates each change."""

    api = 1
    folders = ("wiki", "inbox", RAW)
    writable = ("wiki", RAW, ".vault-meta")
    change = ChangeRequest
    skills = Path(__file__).resolve().parent / "skills"

    def __init__(
        self, wiki: Path, state: Path, *, refresh_delay: float | None = REFRESH_DELAY_SECONDS
    ) -> None:
        """Bind the core to the vault. It keeps its index in there, so `state` stays empty."""
        super().__init__(wiki, state)
        self.core = Core(wiki)
        self.index = Search(self.core, refresh_delay=refresh_delay)
        self._vault = Vault(wiki, folders=self.folders)
        self._changes = Changes(self.core, self._vault)

    def create(self) -> bool:
        """Create the vault with the core's own templates."""
        return self.core.init()

    def open(self) -> Overview:
        """Return the filing mode, the index and the recent context."""
        health = self.core.doctor()
        failing = [name for name, passed in health["checks"].items() if not passed]
        notes = [] if health["ok"] else [f"These checks failed: {', '.join(failing)}"]
        return Overview(
            rules=f"Filing mode: {self.core.mode()}. suggest_path says where a new page belongs.",
            index=self._text("wiki/index.md"),
            recent=self._text("wiki/hot.md"),
            notes=notes,
        )

    def search(self, query: str, limit: int) -> Found:
        """Search the pages with the core's index."""
        return Found(self.index.query(query, limit=limit))

    def check(self) -> list[Finding]:
        """Run the core's health check."""
        report = self.lint_wiki()
        return [
            _finding(kind, item) for kind, items in report.findings.items() for item in _each(items)
        ]

    def plan(self, change: Change) -> Plan:
        """Let the core validate a complete transaction."""
        if not isinstance(change, ChangeRequest):
            change = ChangeRequest(**change.model_dump())
        return self._changes.plan(change)

    def apply(self, plan: Plan) -> Receipt:
        """Run the transaction, then update the search index in the background."""
        receipt = self._changes.apply(plan)
        self.index.refresh_soon()
        return receipt

    def warm(self) -> None:
        """Update the search index in the background."""
        self.index.refresh_soon()

    def tools(self) -> Sequence[Tool]:
        """Offer what only claude-obsidian has."""
        return (
            Tool(self.preview_capture, "Preview a capture"),
            Tool(self.preview_mode, "Preview a filing mode"),
            Tool(self.suggest_path, "Suggest a path"),
            Tool(self.lint_wiki, "Check the evidence"),
        )

    def preview_capture(
        self, paths: Annotated[list[str], Field(min_length=1, max_length=20)]
    ) -> Plan:
        """Plan exact copies of inbox files, of any type, in the raw archive.

        The bytes never pass through the chat, so nothing is lost or altered. Pass
        change_id to apply_change. Each file's new path is its locator as a source.
        """
        return self._changes.plan_capture(paths)

    def preview_mode(self, mode: Mode) -> Plan:
        """Plan a change of the vault's filing method. Existing pages don't move.

        Pass change_id to apply_change after the user agrees.
        """
        return self._changes.plan_mode(mode)

    def suggest_path(
        self,
        kind: Literal["source", "entity", "concept", "question", "session", "research"],
        title: Annotated[str, Field(min_length=1, max_length=1000)],
        mode: Annotated[
            Mode | None, Field(description="Try another mode without setting it")
        ] = None,
    ) -> str:
        """Get the path that the vault's filing mode suggests for a new page."""
        return self.core.route(kind, title, mode=mode)

    def lint_wiki(
        self,
        as_of: Annotated[date | None, Field(description="Judge stale sources on this date")] = None,
        exclude: Annotated[
            list[str] | None,
            Field(max_length=20, description="Patterns to leave out, such as wiki/drafts/*"),
        ] = None,
        strict_properties: Annotated[
            bool, Field(description="Also check the values of types, statuses, dates and tags")
        ] = False,
    ) -> LintReport:
        """Get the full health report, with options. For a quick check, use check_wiki."""
        report = self.core.lint(
            as_of=as_of, exclude=exclude or [], strict_properties=strict_properties
        )
        categories = report["summary"]["category_counts"]
        findings = {name: report[name] for name in categories if report.get(name)}
        return LintReport(issues=report["summary"]["issues_found"], findings=findings)

    def _text(self, path: str) -> str:
        try:
            return self._vault.read(path).text
        except (FileNotFoundError, VaultPathError) as error:
            raise EngineError(str(error)) from error


def _each(items: Any) -> list[Any]:
    if isinstance(items, dict):
        return [{"path": key, "detail": value} for key, value in items.items()]
    return list(items)


def _finding(kind: str, item: Any) -> Finding:
    if not isinstance(item, dict):
        return Finding(kind, str(item), "")
    place = next((name for name in _PLACES if isinstance(item.get(name), str)), None)
    rest = {name: value for name, value in item.items() if name != place}
    return Finding(kind, item[place] if place else "", json.dumps(rest, ensure_ascii=False))
