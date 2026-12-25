"""Stand-ins for upstream's functions that do the same work through wikianywhere's tools.

Each one also runs upstream's original on a copy of the vault. If the two disagree about
accepting a request, or leave different files behind, it raises `DisagreementError`. So a passing
upstream test means that the scenario went through the API with upstream's own outcome.
"""

import copy
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

import anyio
from mcp import Client

from tests.conformance.conftest import package
from tests.conftest import wiki_of
from wikianywhere.engines.claude_obsidian.core import Core
from wikianywhere.server import build_server

LOG = "wiki/log.md"
# The API has no "generic" operation. "markdown" has the same scope: anything in wiki/.
OPERATIONS = {"generic": "markdown"}
WORKFLOWS = {"save", "ingest"}
LOG_ENTRY = re.compile(r"## \[\d{4}-\d{2}-\d{2}\] \w+ \| (?P<title>[^\n]+)\n\n(?P<body>.+)", re.S)


class NotExpressibleError(Exception):
    """The API has no way to ask for this."""


class DisagreementError(AssertionError):
    """wikianywhere and claude-obsidian gave different outcomes."""


class RefusedError(Exception):
    """A tool answered with an error."""


class Api:
    """wikianywhere's tools, called from upstream's synchronous tests."""

    def __init__(self, neighbor: Path | None = None) -> None:
        """Start with no servers and no calls. Each server also holds `neighbor`, if given."""
        self.calls = 0
        self._neighbor = neighbor
        self._servers: dict[Path, Any] = {}
        self._reviewed: dict[str, tuple[str, str]] = {}
        self._operations: dict[str, str] = {}
        self._applied: dict[tuple[Path, str], tuple[str, Any]] = {}

    def call(self, vault: Path, tool: str, **arguments: Any) -> Any:
        """Call one tool of the server for `vault`."""
        self.calls += 1
        if vault not in self._servers:
            wikis = [wiki_of(vault, name="tested")]
            if self._neighbor:
                wikis.append(wiki_of(self._neighbor, name="neighbor"))
            self._servers[vault] = build_server(*wikis)
        if self._neighbor:
            arguments["wiki"] = "tested"

        async def run() -> Any:
            async with Client(self._servers[vault]) as client:
                return await client.call_tool(tool, arguments)

        result = anyio.run(run)
        if result.is_error:
            raise RefusedError("".join(getattr(part, "text", "") for part in result.content))
        return result.structured_content

    # Transactions and workflows

    def inspect(self, original: Callable[..., Any], *, workflow: bool) -> Callable[..., Any]:
        """Replace `inspect_bundle` or `inspect_workflow`."""

        def replacement(vault: Path, bundle: Any, **options: Any) -> Any:
            _only_plain(options)
            theirs, error = _attempt(lambda: original(vault, bundle))
            accepted = theirs is not None and bool(theirs.get("workflow_complete", True))
            preview = self._preview(vault, bundle, accepted=accepted, error=error)
            if error is not None:
                raise error
            if theirs is None or preview is None:
                return theirs
            if workflow and len(preview["problems"]) != len(theirs["workflow_findings"]):
                raise DisagreementError(f"{preview['problems']} != {theirs['workflow_findings']}")
            _same(sorted(file["path"] for file in preview["files"]), _targets(bundle))
            approval = preview["change_id"] or theirs["approval_sha256"]
            self._reviewed[approval] = (_fingerprint(bundle), theirs["approval_sha256"])
            return {**theirs, "approval_sha256": approval}

        return replacement

    def apply(
        self, inspect: Callable[..., Any], original: Callable[..., Any]
    ) -> Callable[..., Any]:
        """Replace `apply_bundle` or `apply_workflow`."""

        def replacement(
            vault: Path, bundle: Any, *, approved_plan_sha256: str | None = None, **options: Any
        ) -> Any:
            _only_plain(options)
            reviewed = self._reviewed.get(approved_plan_sha256 or "")
            if reviewed is not None and reviewed[0] != _fingerprint(bundle):
                raise NotExpressibleError(
                    "an approval always applies the bundle that was previewed"
                )
            again = self._applied.get((vault, _fingerprint(bundle)))
            if again is not None and approved_plan_sha256 in (None, again[0]):
                receipt = self.call(vault, "apply_change", change_id=again[0])
                _same(receipt["paths"], again[1]["changed_paths"])
                return again[1]
            with _copy(vault) as twin:
                plan, error = _attempt(lambda: inspect(twin, bundle))
                theirs: Any = None
                if error is None:
                    known = approved_plan_sha256 is None or reviewed is not None
                    approval = plan["approval_sha256"] if known else approved_plan_sha256
                    theirs, error = _attempt(
                        lambda: original(twin, bundle, approved_plan_sha256=approval)
                    )
                before = _files(vault)
                try:
                    ours = approved_plan_sha256 or self._approve(vault, bundle)
                    receipt = self.call(vault, "apply_change", change_id=ours)
                except RefusedError as refusal:
                    _same(_files(vault), before)
                    if error is None and reviewed is not None:
                        # Something other than the content changed since the review.
                        _, error = _attempt(
                            lambda: original(vault, bundle, approved_plan_sha256=reviewed[1])
                        )
                    if error is None:
                        raise DisagreementError(f"only our tools refused: {refusal}") from refusal
                    raise error from refusal
                if error is not None:
                    raise DisagreementError(f"only claude-obsidian refused: {error}")
                _same(_files(vault), _files(twin))
            _same(sorted(receipt["paths"]), sorted(theirs["changed_paths"]))
            result = {**theirs, "changed_paths": receipt["paths"]}
            self._applied[vault, _fingerprint(bundle)] = (ours, result)
            return result

        return replacement

    def _approve(self, vault: Path, bundle: Any) -> str:
        preview = self.call(vault, "preview_change", change=_change(vault, _loaded(bundle)))
        if not preview["ready"]:
            raise RefusedError(str(preview["problems"]))
        return str(preview["change_id"])

    def _preview(
        self, vault: Path, bundle: Any, *, accepted: bool, error: BaseException | None
    ) -> Any:
        try:
            preview = self.call(vault, "preview_change", change=_change(vault, _loaded(bundle)))
        except RefusedError as refusal:
            if accepted:
                raise DisagreementError(f"only our tools refused: {refusal}") from refusal
            _same_code(str(refusal), error)
            return None
        if preview["ready"] != accepted:
            raise DisagreementError(f"our tools: {preview}; claude-obsidian: {error or 'accepted'}")
        return preview

    # Other tools

    def lint(self, original: Callable[..., Any]) -> Callable[..., Any]:
        """Replace `lint_vault`."""

        def replacement(
            root: Path,
            *,
            as_of: Any = None,
            exclude: Any = None,
            frontmatter_policy: str | None = None,
        ) -> Any:
            if frontmatter_policy not in (None, "generated"):
                raise NotExpressibleError("the tool only turns the strict policy on")
            options = {"as_of": as_of, "exclude": exclude, "frontmatter_policy": frontmatter_policy}
            if isinstance(as_of, datetime) or Path(root).name == "wiki":
                raise NotExpressibleError("the tool takes a date and always checks the whole vault")
            report = original(root, **options)
            day = as_of.isoformat() if isinstance(as_of, date) else as_of
            with _copy(Path(root)) as twin:
                (twin / ".obsidian").mkdir(exist_ok=True)
                theirs = original(twin, **options)
                ours = self.call(
                    twin,
                    "lint_wiki",
                    as_of=day,
                    exclude=list(exclude or []),
                    strict_properties=frontmatter_policy == "generated",
                )
            counts = theirs["summary"]["category_counts"]
            _same(ours["issues"], theirs["summary"]["issues_found"])
            _same(ours["findings"], {name: theirs[name] for name in counts if theirs.get(name)})
            return report

        return replacement

    def route(self, module: Any) -> Callable[..., Any]:
        """Replace `route_path`."""
        original, usual = module.route_path, module.VAULT_ROOT

        def replacement(mode: str, kind: str, name: str, config: Any) -> Any:
            theirs, error = _attempt(lambda: original(mode, kind, name, config))
            with tempfile.TemporaryDirectory() as directory:
                vault = Path(directory, "vault")
                for folder in ("wiki", ".raw", ".obsidian", ".vault-meta"):
                    (vault / folder).mkdir(parents=True)
                if usual != module.VAULT_ROOT:  # the scenario has pages of its own
                    shutil.copytree(module.VAULT_ROOT / "wiki", vault / "wiki", dirs_exist_ok=True)
                text = json.dumps({**config, "mode": mode})
                (vault / ".vault-meta/mode.json").write_text(text)
                try:
                    ours = self.call(vault, "suggest_path", kind=kind, title=name)["result"]
                except RefusedError as refusal:
                    if error is None:
                        raise DisagreementError(f"only our tools refused: {refusal}") from refusal
                    raise error from refusal
            if error is not None:
                raise DisagreementError(f"only claude-obsidian refused: {error}")
            if mode != "zettelkasten":  # those names start with the time and a random number
                _same(ours, theirs)
            return ours

        return replacement

    def capture(self, original: Callable[..., Any]) -> Callable[..., Any]:
        """Replace `capture_filesystem_batch`."""

        def replacement(vault: Path, sources: Any, **options: Any) -> Any:
            _only_plain(options)
            sources = [Path(source) for source in sources]
            paths = [_inside(source, vault) for source in sources]
            with _copy(vault) as twin:
                for outside in vault.parent.glob("*.md"):
                    shutil.copy(outside, twin.parent)
                moved = [Path(path) if path.startswith("..") else twin / path for path in paths]
                theirs, error = _attempt(lambda: original(twin, moved))
                before = _files(vault)
                try:
                    self._capture(vault, paths)
                except RefusedError as refusal:
                    _same(_files(vault), before)
                    if error is None:
                        raise DisagreementError(f"only our tools refused: {refusal}") from refusal
                    raise error from refusal
                if error is not None:
                    raise DisagreementError(f"only claude-obsidian refused: {error}")
                _same(_files(vault), _files(twin))
            return theirs

        return replacement

    def _capture(self, vault: Path, paths: list[str]) -> None:
        preview = self.call(vault, "preview_capture", paths=paths)
        if preview["ready"]:
            self.call(vault, "apply_change", change_id=preview["change_id"])
        elif any(file["action"] != "unchanged" for file in preview["files"]):
            raise RefusedError(str(preview["problems"]))

    # Commands

    def shell(self) -> SimpleNamespace:
        """Replace the `subprocess` module. Commands without a tool still run as they are."""
        return SimpleNamespace(**{**vars(subprocess), "run": self.run})

    def run(self, command: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        """Do what a claude-obsidian command does, but through the tools."""
        script, arguments = Path(command[1]).name, command[2:]
        given, words = _parse(arguments)
        options.setdefault("check", False)
        original = subprocess.run
        if script == "wiki-mode.py" and words[0] in {"get", "route"}:
            theirs = original(command, **options)
            self._same_routing(theirs, words, given)
            return theirs
        if script == "claude-obsidian.py" and words[0] == "lint":
            theirs = original(command, **options)
            if given.get("format") != "markdown":
                ours = self._lint(given)
                _same(ours["issues"], json.loads(theirs.stdout)["summary"]["issues_found"])
            return theirs
        if script == "claude-obsidian.py" and words[:2] in (["mode", "set"], ["capture", "apply"]):
            return self._planned(command, words, given)
        if script == "claude-obsidian.py" and words[:2] == ["mode", "get"]:
            theirs = original(command, **options)
            self._same_routing(theirs, ["get"], given)
            return theirs
        return original(command, **options)

    def _lint(self, given: dict[str, str]) -> Any:
        exclude = [given["exclude"]] if "exclude" in given else []
        with _copy(Path(given["vault"])) as twin:
            (twin / ".obsidian").mkdir(exist_ok=True)
            return self.call(twin, "lint_wiki", as_of=given.get("as-of"), exclude=exclude)

    def _same_routing(
        self, theirs: subprocess.CompletedProcess[str], words: list[str], given: dict[str, str]
    ) -> None:
        with _copy(Path(given["vault"])) as twin:
            for folder in ("wiki", ".raw", ".obsidian"):
                (twin / folder).mkdir(exist_ok=True)
            for page in ("hot", "index"):
                (twin / f"wiki/{page}.md").touch()
            try:
                if words[0] == "get":
                    rules = self.call(twin, "open_wiki")["rules"]
                    ours = rules.removeprefix("Filing mode: ").split(".")[0]
                else:
                    mode = given.get("mode")
                    ours = self.call(
                        twin, "suggest_path", kind=words[1], title=words[2], mode=mode
                    )["result"]
            except RefusedError as refusal:
                if theirs.returncode == 0:
                    raise DisagreementError(f"only our tools refused: {refusal}") from refusal
                return
        answer = theirs.stdout.strip()
        _same(ours, json.loads(answer)["mode"] if answer.startswith("{") else answer)

    def _planned(
        self, command: list[str], words: list[str], given: dict[str, str]
    ) -> subprocess.CompletedProcess[str]:
        vault = Path(given["vault"])
        try:
            if "--apply" in command:
                approval = given.get("approved-plan-sha256", "")
                receipt = self.call(vault, "apply_change", change_id=approval)
                items = [{"stored_path": path} for path in receipt["paths"]]
                receipt["operation_id"] = self._operations[approval]
                receipt["changed_paths"] = receipt["paths"]
                answer = {**receipt, "transaction": receipt, "items": items}
            else:
                # The server picks the time and the ID. Pin them to the ones in the scenario.
                pinned = {"operation-id": "scenario", "generated-at": "2026-07-11T12:00:00Z"}
                pinned |= given
                names = ("operation-id", "generated-at")
                stamp = tuple(part for name in names for part in (f"--{name}", pinned[name]))
                with mock.patch.object(Core, "_stamp", staticmethod(lambda _name: stamp)):
                    preview = (
                        self.call(vault, "preview_mode", mode=words[2])
                        if words[0] == "mode"
                        else self.call(vault, "preview_capture", paths=words[2:])
                    )
                approval = preview["change_id"]
                self._operations[approval] = pinned["operation-id"]
                answer = {"status": "dry-run", "approved_plan_sha256": approval}
        except RefusedError as refusal:
            return subprocess.CompletedProcess(command, 2, "", str(refusal))
        return subprocess.CompletedProcess(command, 0, json.dumps(answer), "")


def _parse(arguments: list[str]) -> tuple[dict[str, str], list[str]]:
    """Split a command into its options and its words."""
    options: dict[str, str] = {}
    words: list[str] = []
    rest = iter(arguments)
    for argument in rest:
        if argument == "--":
            words.extend(rest)
        elif argument in ("--apply", "--strict"):
            continue
        elif argument.startswith("--"):
            options[argument[2:]] = next(rest)
        else:
            words.append(argument)
    return options, words


def _change(vault: Path, bundle: dict[str, Any]) -> dict[str, Any]:
    """Say the same as `bundle` in the words of `preview_change`."""
    extra = set(bundle) - {"schema", "operation_id", "operation_type", "workflow"}
    extra -= {"expected_hashes", "writes"}
    extra = {name for name in extra if bundle[name]}
    if extra:
        raise NotExpressibleError(f"the server manages {', '.join(sorted(extra))}")
    operation = bundle["operation_type"]
    change: dict[str, Any] = {"operation": operation, "title": "Scenario", "files": []}
    if isinstance(operation, str):
        change["operation"] = OPERATIONS.get(operation, operation)
    if "workflow" in bundle and operation not in WORKFLOWS:
        raise NotExpressibleError("only save and ingest are workflows")
    if "workflow" in bundle:
        change["catalogs"] = bundle["workflow"].get("catalogs")
    for write in bundle["writes"]:
        if write.get("mode") not in ("create", "replace"):
            raise NotExpressibleError("the server decides between creating and replacing")
        if set(write) - {"path", "mode", "content"}:
            raise NotExpressibleError("files are sent as text, without modes or local paths")
        if write["path"] == LOG:
            change |= _log_entry(vault, write["content"])
            continue
        if write["path"] not in bundle["expected_hashes"]:
            raise NotExpressibleError("the server always adds the precondition itself")
        expected = bundle["expected_hashes"][write["path"]]
        file = {"path": write["path"], "content": write["content"], "expected_sha256": expected}
        change["files"].append(file)
    return change


def _log_entry(vault: Path, content: str) -> dict[str, str]:
    log = vault / LOG
    before = log.read_text() if log.is_file() else ""
    added = len(content) - len(before)
    starts = [match.start() for match in re.finditer(r"^## \[", content, re.M)]
    chunks = [
        content[at : at + added] for at in starts if content[:at] + content[at + added :] == before
    ]
    entry = LOG_ENTRY.fullmatch(chunks[0].strip()) if chunks else None
    if entry is None:
        raise NotExpressibleError("the server writes the log: a chat sends only a title and a text")
    return {"title": entry["title"], "note": entry["body"]}


def _loaded(bundle: Any) -> dict[str, Any]:
    if isinstance(bundle, dict):
        return copy.deepcopy(bundle)
    raise NotExpressibleError("bundles are never read from a file")


def _fingerprint(bundle: Any) -> str:
    text = json.dumps(bundle, sort_keys=True) if isinstance(bundle, dict) else repr(bundle)
    return hashlib.sha256(text.encode()).hexdigest()


def _targets(bundle: Any) -> list[str]:
    return sorted(write["path"] for write in _loaded(bundle)["writes"])


def _attempt(action: Callable[[], Any]) -> tuple[Any, BaseException | None]:
    error_types = (package("transaction").TransactionError, package("capture").CaptureError)
    try:
        return action(), None
    except (*error_types, ValueError, SystemExit) as error:
        return None, error


def _same_code(refusal: str, error: BaseException | None) -> None:
    """If wikianywhere passes on a code from the core, it must be the one upstream gives."""
    ours = re.search(r"\b([A-Z]+(?:_[A-Z]+)+): ", refusal)
    theirs = getattr(error, "code", None)
    if ours and theirs and ours[1] != theirs:
        raise DisagreementError(f"{ours[1]} != {theirs}")


def _same(ours: object, theirs: object) -> None:
    if isinstance(ours, dict) and isinstance(theirs, dict):
        names = [name for name in {**ours, **theirs} if ours.get(name) != theirs.get(name)]
        ours, theirs = ({name: side.get(name) for name in names} for side in (ours, theirs))
    if ours != theirs:
        raise DisagreementError(f"wikianywhere: {ours!r}; claude-obsidian: {theirs!r}")


def _only_plain(options: dict[str, Any]) -> None:
    given = [name for name, value in options.items() if value is not None]
    if given:
        raise NotExpressibleError(f"the tool has no {', '.join(given)}")


def _inside(source: Path, vault: Path) -> str:
    return source.relative_to(vault).as_posix() if source.is_relative_to(vault) else str(source)


def _files(vault: Path) -> dict[str, bytes]:
    """Read every file that belongs to the user. The log carries the server's own date."""
    found = {}
    for path in vault.rglob("*"):
        name = path.relative_to(vault).as_posix()
        if name.startswith(".vault-meta/") or not path.is_file():
            continue
        data = path.read_bytes()
        if name == LOG:
            data = re.sub(rb"\A# Log\s+", b"", data)
            data = re.sub(rb"^## \[[\d-]+\] ", b"## ", data, count=1, flags=re.M)
        found[name] = data
    return found


class _copy:  # noqa: N801 - reads as a function
    """A disposable copy of a vault, links included."""

    def __init__(self, vault: Path) -> None:
        self._vault = vault

    def __enter__(self) -> Path:
        self._directory = tempfile.TemporaryDirectory()
        twin = Path(self._directory.name).resolve() / "vault"
        shutil.copytree(self._vault, twin, symlinks=True, copy_function=_copy_file)
        for link in [path for path in twin.rglob("*") if path.is_symlink()]:
            target = link.readlink()
            if target.is_relative_to(self._vault):
                link.unlink()
                link.symlink_to(twin / target.relative_to(self._vault))
        return twin

    def __exit__(self, *_: object) -> None:
        self._directory.cleanup()


def _copy_file(source: str, target: str, *, follow_symlinks: bool = True) -> None:
    if stat.S_ISFIFO(os.lstat(source).st_mode):
        os.mkfifo(target)
    else:
        shutil.copy2(source, target, follow_symlinks=follow_symlinks)
