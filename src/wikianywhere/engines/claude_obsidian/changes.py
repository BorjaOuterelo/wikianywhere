"""Turn a small change request into one reviewed, recoverable transaction.

A chat can't compute hashes, invent canonical IDs or cheaply resend whole files.
This module does that bookkeeping. The core still validates the finished bundle,
so nothing here can bypass its rules.
"""

import difflib
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from functools import partial
from typing import Any, Literal, Self

from pydantic import Field, model_validator

from wikianywhere.engines.base import (
    Change,
    EngineError,
    FileChange,
    FileSummary,
    Plan,
    Receipt,
    edited,
    new_change_id,
)
from wikianywhere.engines.claude_obsidian.core import Core, CorePlan, VaultChangedError
from wikianywhere.engines.claude_obsidian.ledgers import (
    CLAIM_LEDGER,
    SOURCE_LEDGER,
    ClaimInput,
    LedgerError,
    SourceInput,
    merge_claims,
    merge_sources,
)
from wikianywhere.vault import Note, Vault, VaultPathError

INDEX = "wiki/index.md"
LOG = "wiki/log.md"
RAW_PREFIX = ".raw/"
INBOX_PREFIX = "inbox/"
MANAGED_FILES = {
    LOG: "note",
    SOURCE_LEDGER: "sources",
    CLAIM_LEDGER: "claims",
}
MAX_FILE_BYTES = 16 * 1024 * 1024

Operation = Literal[
    "save", "ingest", "autoresearch", "lint-fix", "markdown", "canvas", "base", "fold"
]
Mode = Literal["generic", "lyt", "para", "zettelkasten"]
# The core checks these for completeness: catalog, log, hot cache and ledgers.
WORKFLOWS = {"save", "ingest"}
RAW_WRITERS = {"ingest", "autoresearch"}


class ChangeError(EngineError):
    """The request can't become a valid change. The message says how to fix it."""


class ChangeRequest(Change):
    """A change with the evidence and the kind of work that claude-obsidian asks for."""

    operation: Operation = "markdown"
    files: list[FileChange] = Field(min_length=1)
    sources: list[SourceInput] = Field(default_factory=list)
    claims: list[ClaimInput] = Field(default_factory=list)
    catalogs: list[str] = Field(
        default_factory=lambda: [INDEX],
        description="For save and ingest: index pages that link to every page in this change",
    )

    @model_validator(mode="after")
    def _log_where_required(self) -> Self:
        if self.operation in WORKFLOWS and not self.note.strip():
            raise ValueError(f"{self.operation} needs a note, which goes into the log")
        return self


@dataclass(slots=True)
class _Draft:
    """The files of one change, before and after."""

    before: dict[str, Note | None] = field(default_factory=dict)
    after: dict[str, str] = field(default_factory=dict)

    def hashes(self) -> dict[str, str]:
        return {path: _sha256(text) for path, text in self.after.items()}

    def summaries(self) -> list[FileSummary]:
        return [self._summary(path) for path in self.after]

    def _summary(self, path: str) -> FileSummary:
        before, after = self.before[path], self.after[path]
        old = before.text.splitlines() if before else []
        lines = list(difflib.unified_diff(old, after.splitlines(), n=0, lineterm=""))[2:]
        return FileSummary(
            path=path,
            action="create" if before is None else "replace" if lines else "unchanged",
            added=sum(line.startswith("+") for line in lines),
            removed=sum(line.startswith("-") for line in lines),
        )


class Changes:
    """Turn requests into plans that the core has validated."""

    def __init__(
        self,
        core: Core,
        vault: Vault,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """Write through `core`; read the current files through `vault`."""
        self._core = core
        self._vault = vault
        self._clock = clock

    def plan(self, request: ChangeRequest) -> Plan:
        """Validate a change without writing anything."""
        now = self._clock()
        change_id = new_change_id(request.title, now)
        draft = self._draft(request, now)
        workflow = request.operation in WORKFLOWS
        bundle = _bundle(request, draft, change_id)
        report = self._core.inspect(bundle, workflow=workflow)
        problems = [_describe(finding) for finding in report.get("workflow_findings", [])]
        if not problems and not report.get("workflow_complete", True):
            problems = ["the change is incomplete"]
        approval = report["approval_sha256"]
        apply = partial(self._core.apply, bundle, approval, workflow=workflow)
        return Plan(change_id, draft.summaries(), problems, payload=apply)

    def plan_mode(self, mode: Mode) -> Plan:
        """Plan a change of filing method. Existing pages stay where they are."""
        plan = self._core.plan("mode", "set", mode)
        files = [
            FileSummary(write["path"], write["mode"])
            for write in plan.result["operation"]["writes"]
        ]
        return self._planned(f"mode {mode}", plan, files, f"the mode is already {mode}")

    def plan_capture(self, paths: list[str]) -> Plan:
        """Plan byte-exact copies of inbox files in the raw archive."""
        for path in paths:
            if not path.startswith(INBOX_PREFIX):
                raise ChangeError(f"{path} can't be captured: put it under {INBOX_PREFIX} first")
            try:
                self._vault.check(path)
            except VaultPathError as error:
                raise ChangeError(str(error)) from error
        plan = self._core.plan("capture", "apply", *(str(self._vault.root / p) for p in paths))
        files = [
            FileSummary(
                path=item["stored_path"],
                action="create" if item["would_change"] else "unchanged",
                source=item["source"],
            )
            for item in plan.result["items"]
        ]
        return self._planned("capture", plan, files, "these files are already captured")

    def _planned(
        self, title: str, plan: CorePlan, files: list[FileSummary], nothing_to_do: str
    ) -> Plan:
        problems = [] if plan.approval_sha256 else [nothing_to_do]
        apply = partial(self._core.apply_plan, plan)
        return Plan(new_change_id(title, self._clock()), files, problems, payload=apply)

    @staticmethod
    def apply(plan: Plan) -> Receipt:
        """Apply a plan exactly as the core approved it."""
        result: dict[str, Any] = plan.payload()
        return Receipt(plan.change_id, result["changed_paths"])

    def _draft(self, request: ChangeRequest, now: datetime) -> _Draft:
        draft = _Draft()
        for change in request.files:
            _check_writable(change.path, request.operation)
            if change.path in draft.after:
                raise ChangeError(f"{change.path} is listed twice: combine its changes")
            before = self._current(change.path)
            draft.before[change.path] = before
            draft.after[change.path] = _changed_text(change, before)
        if request.note.strip():
            log = self._current(LOG)
            draft.before[LOG] = log
            entry = _log_entry(request, now.date())
            draft.after[LOG] = _with_entry(log.text if log else "# Log\n", entry)
        if request.operation in WORKFLOWS:
            self._include_catalogs(request.catalogs, draft)
        if request.operation == "ingest" or request.sources or request.claims:
            self._merge_ledgers(request, draft, now)
        return draft

    def _include_catalogs(self, catalogs: list[str], draft: _Draft) -> None:
        # The core wants every catalog bound to the change, even an unchanged one.
        for path in catalogs:
            if path in draft.after:
                continue
            catalog = self._current(path)
            if catalog is None:
                raise ChangeError(f"catalog {path} does not exist")
            draft.before[path] = catalog
            draft.after[path] = catalog.text

    def _merge_ledgers(self, request: ChangeRequest, draft: _Draft, now: datetime) -> None:
        sources, claims = self._current(SOURCE_LEDGER), self._current(CLAIM_LEDGER)
        if sources is None or claims is None:
            raise ChangeError("the vault has no ledgers: run `wikianywhere init` on the server")
        try:
            merged_sources, ids = merge_sources(
                sources.text,
                request.sources,
                now,
                self._hash_lookup(draft),
                self._core.source_ids,
            )
            merged_claims = merge_claims(claims.text, request.claims, now, ids)
        except LedgerError as error:
            raise ChangeError(str(error)) from error
        draft.before |= {SOURCE_LEDGER: sources, CLAIM_LEDGER: claims}
        draft.after |= {SOURCE_LEDGER: merged_sources, CLAIM_LEDGER: merged_claims}

    def _hash_lookup(self, draft: _Draft) -> Callable[[str], str | None]:
        planned = draft.hashes()

        def lookup(path: str) -> str | None:
            if path in planned:
                return planned[path]
            note = self._current(path)
            return note.sha256 if note else None

        return lookup

    def _current(self, path: str) -> Note | None:
        try:
            return self._vault.read(path, max_bytes=MAX_FILE_BYTES)
        except FileNotFoundError:
            return None
        except VaultPathError as error:
            raise ChangeError(str(error)) from error


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _check_writable(path: str, operation: Operation) -> None:
    if path in MANAGED_FILES:
        raise ChangeError(f"{path} is managed: use the {MANAGED_FILES[path]!r} field instead")
    allowed = ("wiki/", RAW_PREFIX) if operation in RAW_WRITERS else ("wiki/",)
    if not path.startswith(allowed):
        raise ChangeError(
            f"{path} can't be written: {operation} writes under {' or '.join(allowed)}"
        )


def _changed_text(change: FileChange, before: Note | None) -> str:
    path = change.path
    if before is not None and path.startswith(RAW_PREFIX):
        raise ChangeError(f"{path} exists, and raw sources are create-only: use a new name")
    if change.expected_sha256 and (before is None or before.sha256 != change.expected_sha256):
        raise VaultChangedError("STALE_READ", f"{path} changed since it was read: read it again")
    if change.content is not None and before is not None and not change.expected_sha256:
        raise ChangeError(f"{path} exists: read it and pass its expected_sha256, or use edits")
    return edited(change, before.text if before else None)


def _log_entry(request: ChangeRequest, today: date) -> str:
    heading = f"## [{today.isoformat()}] {request.operation} | {request.title}"
    return f"{heading}\n\n{request.note.strip()}\n"


def _with_entry(log: str, entry: str) -> str:
    """Place `entry` above the first existing entry, below the introduction."""
    lines = log.splitlines(keepends=True)
    first = next((n for n, line in enumerate(lines) if line.startswith("## ")), None)
    if first is None:
        return f"{log.rstrip()}\n\n{entry}"
    return f"{''.join(lines[:first])}{entry}\n{''.join(lines[first:])}"


def _bundle(request: ChangeRequest, draft: _Draft, change_id: str) -> dict[str, Any]:
    bundle: dict[str, Any] = {
        "schema": "claude-obsidian.transaction.v1",
        "operation_id": change_id,
        "operation_type": request.operation,
        "expected_hashes": {
            path: note.sha256 if note else None for path, note in draft.before.items()
        },
        "writes": [
            {
                "path": path,
                "mode": "replace" if draft.before[path] else "create",
                "content": text,
            }
            for path, text in draft.after.items()
        ],
    }
    if request.operation in WORKFLOWS:
        bundle["workflow"] = {"catalogs": request.catalogs}
    return bundle


def _describe(finding: Any) -> str:
    if not isinstance(finding, dict):
        return str(finding)
    message = finding.get("message") or json.dumps(finding, sort_keys=True)
    return f"{finding.get('code', 'PROBLEM')}: {message}"
