"""The lint tool must report what upstream's lint engine reports."""

import shutil
from pathlib import Path
from typing import Any

import pytest

from tests.conformance.conftest import FIXTURES, Connect, package

pytestmark = pytest.mark.anyio


async def lint_both_ways(vault: Path, connect: Connect) -> tuple[Any, dict[str, Any]]:
    engine = package("lint_engine")
    async with connect(vault) as client:
        result = await client.call_tool("lint_wiki", {})
    return result.structured_content, engine.lint_vault(vault)


async def test_lint_matches_upstream_on_its_broken_vault(tmp_path: Path, connect: Connect) -> None:
    vault = Path(shutil.copytree(FIXTURES / "lint/vault", tmp_path / "vault"))
    (vault / ".obsidian").mkdir()

    ours, theirs = await lint_both_ways(vault, connect)

    counts = theirs["summary"]["category_counts"]
    assert ours["issues"] == theirs["summary"]["issues_found"] > 0
    assert ours["findings"] == {name: theirs[name] for name in counts if theirs.get(name)}


async def test_the_shipped_sample_vault_is_clean(sample_vault: Path, connect: Connect) -> None:
    ours, theirs = await lint_both_ways(sample_vault, connect)

    assert ours["issues"] == theirs["summary"]["issues_found"]
