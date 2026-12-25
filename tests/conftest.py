"""Shared fixtures. Tests run against the real vendored core, never a mock of it."""

import shutil
from pathlib import Path

import pytest

from wikianywhere.engines.claude_obsidian import ClaudeObsidianEngine
from wikianywhere.engines.claude_obsidian.core import Core
from wikianywhere.wikis import Wiki


def wiki_of(vault: Path, *, name: str = "wiki", refresh_delay: float | None = None) -> Wiki:
    """Serve a vault of claude-obsidian."""
    state = vault.parent / f"{vault.name}-state"
    return Wiki(ClaudeObsidianEngine(vault, state, refresh_delay=refresh_delay), name=name)


@pytest.fixture(scope="session")
def seed_vault(tmp_path_factory: pytest.TempPathFactory) -> Path:
    vault = tmp_path_factory.mktemp("seed") / "vault"
    Core(vault).init()
    return vault


@pytest.fixture
def vault(seed_vault: Path, tmp_path: Path) -> Path:
    """Return a private copy of a freshly initialized vault."""
    target = tmp_path / "vault"
    shutil.copytree(seed_vault, target)
    return target


@pytest.fixture
def core(vault: Path) -> Core:
    return Core(vault)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
