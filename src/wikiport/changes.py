"""Turn a small change request into one reviewed, recoverable transaction.

A chat can't compute hashes, invent canonical IDs or cheaply resend whole files.
This module does that bookkeeping. The core still validates the finished bundle,
so nothing here can bypass its rules.
"""

import difflib
import hashlib
import json
import secrets
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from wikiport.core import Core, VaultChangedError
from wikiport.ledgers import (
    CLAIM_LEDGER,
    SOURCE_LEDGER,
    ClaimInput,
    Evidence,
    LedgerError,
    SourceInput,
    merge_claims,
    merge_sources,
)
from wikiport.vault import Note, Vault, VaultPathError

__all__ = [
    "ChangeError",
    "ChangeRequest",
    "Changes",
    "ClaimInput",
    "Edit",
    "Evidence",
    "FileChange",
    "FileSummary",
    "LogEntry",
    "Preview",
    "Receipt",
    "SourceInput",
]

INDEX = "wiki/index.md"
LOG = "wiki/log.md"
RAW_PREFIX = ".raw/"
MANAGED_FILES = {
    LOG: "log",
    SOURCE_LEDGER: "sources",
    CLAIM_LEDGER: "claims",
}
PREVIEW_LIFETIME = timedelta(minutes=30)
MAX_PREVIEWS = 20
MAX_FILE_BYTES = 16 * 1024 * 1024

Operation = Literal["save", "ingest", "lint-fix"]


class ChangeError(ValueError):
    """The request can't become a valid change. The message says how to fix it."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Edit(_Model):
    """Replace one exact piece of text. It must occur exactly once in the file."""

    old: str = Field(min_length=1)
    new: str


class FileChange(_Model):
    """A new file, a full replacement, or edits to an existing file."""

    path: str = Field(description="Path from the vault root, under wiki/ or .raw/")
    content: str | None = Field(default=None, description="The whole file")
    edits: list[Edit] | None = Field(
        default=None, description="Exact replacements in an existing file. Prefer this to content."
    )
    expected_sha256: str | None = Field(
        default=None,
        description="The hash from read_notes. Required to replace an existing file with content.",
    )

    @model_validator(mode="after")
    def _one_kind_of_change(self) -> Self:
        if (self.content is None) == (not self.edits):
            raise ValueError("give either content or edits")
        return self


class LogEntry(_Model):
    """One entry for wiki/log.md. The server adds the date and places it first."""

    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1)

    @field_validator("title")
    @classmethod
    def _single_line(cls, title: str) -> str:
        if len(title.splitlines()) != 1:
            raise ValueError("the title must fit on one line")
        return title.strip()


class ChangeRequest(_Model):
    """Everything that belongs to one operation."""

    operation: Operation
    files: list[FileChange] = Field(min_length=1)
    log: LogEntry | None = Field(default=None, description="Required for save and ingest")
    sources: list[SourceInput] = Field(default_factory=list)
    claims: list[ClaimInput] = Field(default_factory=list)
    catalogs: list[str] = Field(
        default_factory=lambda: [INDEX],
        description="Index pages that link to every page in this change",
    )

    @model_validator(mode="after")
    def _log_where_required(self) -> Self:
        if self.operation != "lint-fix" and self.log is None:
            raise ValueError(f"a log entry is required for {self.operation}")
        return self


@dataclass(frozen=True, slots=True)
class FileSummary:
    """What a change does to one file."""

    path: str
    action: Literal["create", "replace", "unchanged"]
    added: int
    removed: int


@dataclass(frozen=True, slots=True)
class Preview:
    """The result of validating a change. Only a ready preview can be applied."""

    ready: bool
    approval_sha256: str | None
    files: list[FileSummary]
    problems: list[str]


@dataclass(frozen=True, slots=True)
class Receipt:
    """Proof of an applied change."""

    operation_id: str
    changed_paths: list[str]


@dataclass(frozen=True, slots=True)
class _Pending:
    bundle: dict[str, Any]
    workflow: bool
    expires: datetime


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
    """Preview changes, remember them for a while and apply the approved ones."""

    def __init__(
        self,
        core: Core,
        vault: Vault,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        max_previews: int = MAX_PREVIEWS,
    ) -> None:
        """Write through `core`; read the current files through `vault`."""
        self._core = core
        self._vault = vault
        self._clock = clock
        self._max_previews = max_previews
        self._pending: OrderedDict[str, _Pending] = OrderedDict()
        self._lock = threading.Lock()

    def preview(self, request: ChangeRequest) -> Preview:
        """Validate a change without writing anything."""
        now = self._clock()
        draft = self._draft(request, now)
        workflow = request.operation != "lint-fix"
        bundle = _bundle(request, draft, now)
        report = self._core.inspect(bundle, workflow=workflow)
        problems = [_describe(finding) for finding in report.get("workflow_findings", [])]
        ready = bool(report.get("workflow_complete", True)) and not problems
        approval = report["approval_sha256"] if ready else None
        if approval:
            self._remember(approval, _Pending(bundle, workflow, now + PREVIEW_LIFETIME))
        return Preview(ready, approval, draft.summaries(), problems)

    def apply(self, approval_sha256: str) -> Receipt:
        """Apply a previewed change exactly as it was approved."""
        with self._lock:
            pending = self._pending.pop(approval_sha256, None)
        if pending is None:
            raise ChangeError("no such preview: call preview_change and use its approval_sha256")
        if pending.expires < self._clock():
            raise ChangeError("this preview has expired: call preview_change again")
        result = self._core.apply(pending.bundle, approval_sha256, workflow=pending.workflow)
        return Receipt(result["operation_id"], result["changed_paths"])

    def _remember(self, approval: str, pending: _Pending) -> None:
        with self._lock:
            self._pending[approval] = pending
            while len(self._pending) > self._max_previews:
                self._pending.popitem(last=False)

    def _draft(self, request: ChangeRequest, now: datetime) -> _Draft:
        draft = _Draft()
        for change in request.files:
            _check_writable(change.path, request.operation)
            if change.path in draft.after:
                raise ChangeError(f"{change.path} is listed twice: combine its changes")
            before = self._current(change.path)
            draft.before[change.path] = before
            draft.after[change.path] = _changed_text(change, before)
        if request.log is not None:
            log = self._current(LOG)
            draft.before[LOG] = log
            entry = _log_entry(request.log, request.operation, now.date())
            draft.after[LOG] = _with_entry(log.text if log else "# Log\n", entry)
        if request.operation != "lint-fix":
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
            raise ChangeError("the vault has no ledgers: run `wikiport init` on the server")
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
    allowed = ("wiki/", RAW_PREFIX) if operation == "ingest" else ("wiki/",)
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
    if change.content is not None:
        if before is not None and not change.expected_sha256:
            raise ChangeError(f"{path} exists: read it and pass its expected_sha256, or use edits")
        return change.content
    if before is None:
        raise ChangeError(f"{path} does not exist: use content to create it")
    text = before.text
    for edit in change.edits or []:
        matches = text.count(edit.old)
        if matches != 1:
            reason = "was not found" if matches == 0 else "occurs more than once"
            raise ChangeError(f"{path}: the text to replace {reason}: {edit.old[:80]!r}")
        text = text.replace(edit.old, edit.new)
    return text


def _log_entry(entry: LogEntry, operation: Operation, today: date) -> str:
    return f"## [{today.isoformat()}] {operation} | {entry.title}\n\n{entry.body.strip()}\n"


def _with_entry(log: str, entry: str) -> str:
    """Place `entry` above the first existing entry, below the introduction."""
    lines = log.splitlines(keepends=True)
    first = next((n for n, line in enumerate(lines) if line.startswith("## ")), None)
    if first is None:
        return f"{log.rstrip()}\n\n{entry}"
    return f"{''.join(lines[:first])}{entry}\n{''.join(lines[first:])}"


def _bundle(request: ChangeRequest, draft: _Draft, now: datetime) -> dict[str, Any]:
    bundle: dict[str, Any] = {
        "schema": "claude-obsidian.transaction.v1",
        "operation_id": f"{request.operation}-{now:%Y%m%dt%H%M%S}-{secrets.token_hex(3)}",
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
    if request.operation != "lint-fix":
        bundle["workflow"] = {"catalogs": request.catalogs}
    return bundle


def _describe(finding: Any) -> str:
    if not isinstance(finding, dict):
        return str(finding)
    message = finding.get("message") or json.dumps(finding, sort_keys=True)
    return f"{finding.get('code', 'PROBLEM')}: {message}"
