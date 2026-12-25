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
from functools import partial
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from wikianywhere.engines.claude_obsidian.core import Core, Plan, VaultChangedError
from wikianywhere.engines.claude_obsidian.ledgers import (
    CLAIM_LEDGER,
    SOURCE_LEDGER,
    ClaimInput,
    Evidence,
    LedgerError,
    SourceInput,
    merge_claims,
    merge_sources,
)
from wikianywhere.vault import Note, Vault, VaultPathError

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
INBOX_PREFIX = "inbox/"
MANAGED_FILES = {
    LOG: "log",
    SOURCE_LEDGER: "sources",
    CLAIM_LEDGER: "claims",
}
PREVIEW_LIFETIME = timedelta(minutes=30)
MAX_PREVIEWS = 20
MAX_FILE_BYTES = 16 * 1024 * 1024

Operation = Literal[
    "save", "ingest", "autoresearch", "lint-fix", "markdown", "canvas", "base", "fold"
]
Mode = Literal["generic", "lyt", "para", "zettelkasten"]
# The core checks these for completeness: catalog, log, hot cache and ledgers.
WORKFLOWS = {"save", "ingest"}
RAW_WRITERS = {"ingest", "autoresearch"}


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
        description="For save and ingest: index pages that link to every page in this change",
    )

    @model_validator(mode="after")
    def _log_where_required(self) -> Self:
        if self.operation in WORKFLOWS and self.log is None:
            raise ValueError(f"a log entry is required for {self.operation}")
        return self


@dataclass(frozen=True)
class FileSummary:
    """What a change does to one file."""

    path: str
    action: Literal["create", "replace", "unchanged"]
    added: int
    removed: int
    source: str | None = None


@dataclass(frozen=True)
class Preview:
    """The result of validating a change. Only a ready preview can be applied."""

    ready: bool
    approval_sha256: str | None
    files: list[FileSummary]
    problems: list[str]


@dataclass(frozen=True)
class Receipt:
    """Proof of an applied change."""

    operation_id: str
    changed_paths: list[str]


@dataclass(slots=True)
class _Pending:
    apply: Callable[[], dict[str, Any]]
    expires: datetime
    receipt: Receipt | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)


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
        workflow = request.operation in WORKFLOWS
        bundle = _bundle(request, draft, now)
        report = self._core.inspect(bundle, workflow=workflow)
        problems = [_describe(finding) for finding in report.get("workflow_findings", [])]
        ready = bool(report.get("workflow_complete", True)) and not problems
        approval = report["approval_sha256"] if ready else None
        if approval:
            self._remember(approval, partial(self._core.apply, bundle, approval, workflow=workflow))
        return Preview(ready, approval, draft.summaries(), problems)

    def preview_mode(self, mode: Mode) -> Preview:
        """Plan a change of filing method. Existing pages stay where they are."""
        plan = self._core.plan("mode", "set", mode)
        files = [
            FileSummary(write["path"], write["mode"], added=0, removed=0)
            for write in plan.result["operation"]["writes"]
        ]
        return self._planned(plan, files, f"the mode is already {mode}")

    def preview_capture(self, paths: list[str]) -> Preview:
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
                added=0,
                removed=0,
                source=item["source"],
            )
            for item in plan.result["items"]
        ]
        return self._planned(plan, files, "these files are already captured")

    def _planned(self, plan: Plan, files: list[FileSummary], nothing_to_do: str) -> Preview:
        if plan.approval_sha256 is None:
            return Preview(False, None, files, [nothing_to_do])
        self._remember(plan.approval_sha256, partial(self._core.apply_plan, plan))
        return Preview(True, plan.approval_sha256, files, [])

    def apply(self, approval_sha256: str) -> Receipt:
        """Apply a previewed change exactly as it was approved.

        Asking again returns the first receipt, in case the reply got lost.
        """
        with self._lock:
            pending = self._pending.get(approval_sha256)
        if pending is None:
            raise ChangeError("no such preview: preview again and use its approval_sha256")
        with pending.lock:
            if pending.receipt is not None:
                return pending.receipt
            if pending.expires < self._clock():
                raise ChangeError("this preview has expired: preview again")
            result = pending.apply()
            pending.receipt = Receipt(result["operation_id"], result["changed_paths"])
            return pending.receipt

    def _remember(self, approval: str, apply: Callable[[], dict[str, Any]]) -> None:
        with self._lock:
            self._pending[approval] = _Pending(apply, self._clock() + PREVIEW_LIFETIME)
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
    if request.operation in WORKFLOWS:
        bundle["workflow"] = {"catalogs": request.catalogs}
    return bundle


def _describe(finding: Any) -> str:
    if not isinstance(finding, dict):
        return str(finding)
    message = finding.get("message") or json.dumps(finding, sort_keys=True)
    return f"{finding.get('code', 'PROBLEM')}: {message}"
