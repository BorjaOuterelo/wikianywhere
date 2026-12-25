"""Run the vendored claude-obsidian command line and turn its results into Python."""

import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from wikianywhere.engines.base import BusyError, EngineError, PageChangedError

EXIT_VAULT_CHANGED = 75
LOCK_TIMEOUT = "LOCK_TIMEOUT"
DEFAULT_TIMEOUT_SECONDS = 120.0

_PACKAGE_DIR = Path(__file__).resolve().parent
_CORE_HOME_CANDIDATES = (
    _PACKAGE_DIR / "_core",
    _PACKAGE_DIR.parents[3] / "vendor" / "claude-obsidian",
)
_INHERITED_ENVIRONMENT = ("HOME", "PATH", "TMPDIR", "TZ")


class CoreError(EngineError):
    """The core refused a request or failed."""

    def __init__(self, code: str, message: str) -> None:
        """Keep the core's error code next to its message."""
        super().__init__(f"{code}: {message}")
        self.code = code


class VaultChangedError(CoreError, PageChangedError):
    """The vault changed since it was read."""


class VaultBusyError(CoreError, BusyError):
    """Another program is writing. The same request can work a moment later."""


@dataclass(frozen=True, slots=True)
class CorePlan:
    """A dry run, pinned so that applying it repeats exactly the same command."""

    command: tuple[str, ...]
    approval_sha256: str | None  # None when there is nothing to do
    result: dict[str, Any]


def find_core_home() -> Path:
    """Return the bundled core, or the submodule in a source checkout."""
    for candidate in _CORE_HOME_CANDIDATES:
        if (candidate / "scripts" / "claude-obsidian.py").is_file():
            return candidate
    raise CoreError("CORE_MISSING", "claude-obsidian is missing; run `git submodule update --init`")


class Core:
    """One vault, operated through the claude-obsidian command line."""

    def __init__(
        self,
        vault: Path,
        *,
        home: Path | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        """Bind the core to `vault` without touching the disk."""
        self.vault = vault
        self.home = home or find_core_home()
        self.timeout = timeout
        # The core's own lock gives up after seconds, and one save can take longer on a
        # NAS. Everything here that writes holds this one first, so that it waits its turn.
        self.writing = threading.RLock()

    def init(self) -> bool:
        """Create the vault. Return False if it already exists."""
        if (self.vault / ".claude-obsidian.json").exists():
            return False
        command = ("init", str(self.vault), *self._stamp("init"))
        result = self._cli(*command)
        self.apply_plan(CorePlan(command, result["approved_plan_sha256"], result))
        return True

    def doctor(self) -> dict[str, Any]:
        """Report whether the vault is ready to use."""
        return self._cli("doctor", "--vault", str(self.vault))

    def mode(self) -> str:
        """Return how the vault organizes its pages, such as `generic` or `para`."""
        return str(self._cli("mode", "get", "--vault", str(self.vault))["mode"])

    def lint(
        self,
        *,
        as_of: date | None = None,
        exclude: Sequence[str] = (),
        strict_properties: bool = False,
    ) -> dict[str, Any]:
        """Run the deterministic, read-only health check, judging freshness on `as_of`."""
        options = [f"--as-of={as_of.isoformat()}"] if as_of else []
        options += [f"--exclude={pattern}" for pattern in exclude]
        if strict_properties:
            options.append("--frontmatter-policy=generated")
        return self._cli("lint", "--vault", str(self.vault), *options)

    def route(self, kind: str, title: str, *, mode: str | None = None) -> str:
        """Suggest where a new page belongs, under the vault's filing mode or another."""
        options = [f"--mode={mode}"] if mode else []
        return self.script("wiki-mode.py", "route", *options, "--", kind, title).strip()

    def plan(self, *command: str) -> CorePlan:
        """Dry-run a core command that applies its own reviewed plan."""
        pinned = (*command, "--vault", str(self.vault), *self._stamp(command[0]))
        result = self._cli(*pinned)
        return CorePlan(pinned, result.get("approved_plan_sha256"), result)

    def apply_plan(self, plan: CorePlan) -> dict[str, Any]:
        """Apply exactly what `plan` showed and return the transaction's result."""
        if plan.approval_sha256 is None:
            raise CoreError("NOTHING_TO_APPLY", "this plan changes nothing")
        approval = ("--approved-plan-sha256", plan.approval_sha256, "--apply")
        with self.writing:
            result = self._cli(*plan.command, *approval)
        transaction: dict[str, Any] = result.get("transaction", result)
        return transaction

    def inspect(self, bundle: Mapping[str, Any], *, workflow: bool = False) -> dict[str, Any]:
        """Validate a transaction bundle without writing anything."""
        return self._with_bundle(bundle, "inspect", workflow=workflow)

    def apply(
        self, bundle: Mapping[str, Any], approval_sha256: str, *, workflow: bool = False
    ) -> dict[str, Any]:
        """Apply the exact bundle that `inspect` approved."""
        approval = ("--approved-plan-sha256", approval_sha256)
        with self.writing:
            return self._with_bundle(bundle, "apply", *approval, workflow=workflow)

    def script(self, name: str, *arguments: str) -> str:
        """Run one of the core's helper scripts against the vault."""
        script = str(self.home / "scripts" / name)
        return self._python([script, "--vault", str(self.vault), *arguments])

    def source_ids(self, sources: Sequence[tuple[str, str, str | None]]) -> list[str]:
        """Return the canonical ID of each (kind, locator, sha256)."""
        if not sources:
            return []
        command = [str(_PACKAGE_DIR / "_bridge.py"), str(self.home)]
        result: list[str] = json.loads(self._python(command, stdin=json.dumps(sources)))
        return result

    @staticmethod
    def _stamp(name: str) -> tuple[str, ...]:
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        return ("--operation-id", f"{name}-{secrets.token_hex(6)}", "--generated-at", now)

    @staticmethod
    def environment() -> dict[str, str]:
        """Return the few variables the core needs, so it never sees our secrets."""
        inherited = {key: os.environ[key] for key in _INHERITED_ENVIRONMENT if key in os.environ}
        return {**inherited, "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}

    def _with_bundle(
        self, bundle: Mapping[str, Any], action: str, *arguments: str, workflow: bool
    ) -> dict[str, Any]:
        with tempfile.TemporaryDirectory(prefix="wikianywhere-") as directory:
            path = Path(directory) / "bundle.json"
            path.write_text(json.dumps(bundle), encoding="utf-8")
            command = "workflow" if workflow else "transaction"
            return self._cli(command, action, str(path), "--vault", str(self.vault), *arguments)

    def _cli(self, *arguments: str) -> dict[str, Any]:
        output = self._python([str(self.home / "scripts" / "claude-obsidian.py"), *arguments])
        try:
            result = json.loads(output)
        except json.JSONDecodeError as error:
            raise CoreError("CORE_OUTPUT", "the core returned invalid JSON") from error
        if not isinstance(result, dict):
            raise CoreError("CORE_OUTPUT", "the core returned an unexpected result")
        return result

    def _python(self, arguments: Sequence[str], *, stdin: str = "") -> str:
        try:
            process = subprocess.run(  # noqa: S603 - fixed program, no shell
                [sys.executable, "-I", *arguments],
                input=stdin,
                capture_output=True,
                check=False,
                encoding="utf-8",
                env=self.environment(),
                timeout=self.timeout,
            )
        except subprocess.TimeoutExpired as error:
            raise CoreError("CORE_TIMEOUT", f"no result after {self.timeout:g} seconds") from error
        if process.returncode == 0 or (process.returncode == 1 and process.stdout.strip()):
            return process.stdout
        raise self._error(process.returncode, process.stderr)

    def _error(self, exit_code: int, stderr: str) -> CoreError:
        lines = [line for line in stderr.splitlines() if line.strip()]
        last = lines[-1].removeprefix("ERR ") if lines else f"exit code {exit_code}"
        code, separator, message = last.partition(": ")
        if not separator or not code.replace("_", "").isalnum() or not code.isupper():
            code, message = "CORE_FAILED", last
        message = message.replace(str(self.vault), "<vault>")
        if code == LOCK_TIMEOUT:
            return VaultBusyError(code, message)
        kind = VaultChangedError if exit_code == EXIT_VAULT_CHANGED else CoreError
        return kind(code, message)
