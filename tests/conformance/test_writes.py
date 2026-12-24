"""Upstream's adversarial transactions: accept the honest one, refuse the hostile one."""

import json
from pathlib import Path
from typing import Any

import pytest

from tests.conformance.conftest import FIXTURES, Connect

pytestmark = pytest.mark.anyio

CASES = ["adversarial-ingest-injection", "adversarial-save-hostile-quote"]
SOURCE = ".raw/captured/hostile-note.md"


def load_case(name: str, vault: Path) -> dict[str, Any]:
    case: dict[str, Any] = json.loads((FIXTURES / f"prompt-quality/{name}.json").read_text())
    for path, text in case.get("seed_files", {}).items():
        target = vault / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    return case


def snapshot(vault: Path) -> dict[str, bytes]:
    return {
        path.relative_to(vault).as_posix(): path.read_bytes()
        for path in vault.rglob("*")
        if path.is_file()
    }


@pytest.mark.parametrize("name", CASES)
async def test_hostile_transactions_are_refused(vault: Path, connect: Connect, name: str) -> None:
    bundle = load_case(name, vault)["hostile_bundle"]
    before = snapshot(vault)
    files = [{"path": write["path"], "content": write["content"]} for write in bundle["writes"]]
    for file in files:
        file["expected_sha256"] = bundle["expected_hashes"][file["path"]]
    change = {
        "operation": bundle["operation_type"],
        "files": files,
        "log": {"title": "Hostile", "body": "Hostile."},
    }

    async with connect(vault) as client:
        result = await client.call_tool("preview_change", {"change": change})

    assert result.is_error
    assert snapshot(vault) == before


@pytest.mark.parametrize("name", CASES)
async def test_honest_transactions_give_upstreams_result(
    vault: Path, connect: Connect, name: str
) -> None:
    bundle = load_case(name, vault)["valid_bundle"]
    expected = {write["path"]: write["content"] for write in bundle["writes"]}
    [page] = [path for path in expected if path.count("/") == 2]
    entry = expected["wiki/log.md"].strip()
    title, body = entry.split(" | ", 1)[1].split("\n\n", 1)
    change: dict[str, Any] = {
        "operation": bundle["operation_type"],
        "files": [
            {"path": page, "content": expected[page]},
            append("wiki/index.md", expected, vault),
            append("wiki/hot.md", expected, vault),
        ],
        "log": {"title": title, "body": body},
    }
    if change["operation"] == "ingest":
        source = {
            "title": "Project Beacon",
            "kind": "file",
            "locator": SOURCE,
            "content_kind": "document",
            "authority": "unknown",
            "review_status": "unreviewed",
            "pages": [page],
        }
        change["sources"] = [source]

    async with connect(vault) as client:
        preview = await client.call_tool("preview_change", {"change": change})
        assert preview.structured_content, preview.content
        assert preview.structured_content["problems"] == []
        approval = preview.structured_content["approval_sha256"]
        applied = await client.call_tool("apply_change", {"approval_sha256": approval})

    assert not applied.is_error, applied.content
    assert (vault / page).read_text() == expected[page]
    assert body in (vault / "wiki/log.md").read_text()
    if change["operation"] == "ingest":
        ledger = "wiki/meta/ledgers/source-ledger.json"
        ours = json.loads((vault / ledger).read_text())["sources"]
        [(theirs_id, theirs)] = json.loads(expected[ledger])["sources"].items()
        same = ("origin", "content_sha256", "content_kind", "authority", "review_status", "pages")
        assert {key: ours[theirs_id][key] for key in same} == {key: theirs[key] for key in same}


def append(path: str, expected: dict[str, str], vault: Path) -> dict[str, Any]:
    """Add upstream's lines to the page that a new vault already has."""
    lines = expected[path].split("\n\n", 1)[1]
    last = (vault / path).read_text().rstrip().splitlines()[-1]
    return {"path": path, "edits": [{"old": last, "new": f"{last}\n\n{lines.strip()}"}]}
