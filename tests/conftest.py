"""Shared fixtures. Tests run against the real vendored core, never a mock of it."""

import shutil
from pathlib import Path

import pytest

from wikianywhere.engines.claude_obsidian.core import Core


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
