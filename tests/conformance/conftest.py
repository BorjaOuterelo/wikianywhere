"""Hold wikianywhere to claude-obsidian's own fixtures, evaluators and rules."""

import importlib
import importlib.util
import shutil
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from types import ModuleType

import pytest
from mcp import Client

from wikianywhere.engines.claude_obsidian.core import Core
from wikianywhere.server import build_server
from wikianywhere.vault import Vault
from wikianywhere.wikis import Wiki

UPSTREAM = Path(__file__).parents[2] / "vendor/claude-obsidian"
FIXTURES = UPSTREAM / "tests/fixtures"

Connect = Callable[[Path], AbstractAsyncContextManager[Client]]


sys.path.insert(0, str(UPSTREAM))


def package(name: str) -> ModuleType:
    """Import a module of the upstream package."""
    return importlib.import_module(f"claude_obsidian.{name}")


def load(path: Path) -> ModuleType:
    """Import one upstream file that is not part of a package."""
    spec = importlib.util.spec_from_file_location(f"upstream_{path.stem}", path)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def connect() -> Connect:
    """Return a function that serves a vault and connects a client to it."""

    @asynccontextmanager
    async def connected(vault: Path) -> AsyncIterator[Client]:
        async with Client(build_server(Wiki(Core(vault), Vault(vault)))) as client:
            yield client

    return connected


@pytest.fixture
def sample_vault(tmp_path: Path) -> Path:
    """Copy the sample vault that upstream ships."""
    return Path(shutil.copytree(UPSTREAM / "examples/sample-vault", tmp_path / "sample"))
