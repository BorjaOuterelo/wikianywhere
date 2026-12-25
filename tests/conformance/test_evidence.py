"""Upstream's rules for evidence, asked through the tools.

Upstream tests these rules by calling its ledger functions directly. These are the same
scenarios, sent as a chat would send them.
"""

from pathlib import Path
from typing import Any

import pytest

from tests.conformance.conftest import Connect

pytestmark = pytest.mark.anyio

A, B = "https://a.example/report", "https://b.example/report"
PAGE = "wiki/concepts/Tea.md"


def source(locator: str, **changes: Any) -> dict[str, Any]:
    usual = {"kind": "url", "content_kind": "webpage", "authority": "official", "title": "Report"}
    return {**usual, "locator": locator, **changes}


def claim(*supporting: str, against: str | None = None, **changes: Any) -> dict[str, Any]:
    evidence = [{"source": name, "relation": "supports"} for name in supporting]
    if against:
        evidence.append({"source": against, "relation": "contradicts"})
    usual = {"text": "Tea is a drink.", "path": PAGE, "assessment": "accepted"}
    return {**usual, "confidence": "high", "evidence": evidence, **changes}


async def preview(
    vault: Path, connect: Connect, sources: list[dict[str, Any]], record: dict[str, Any]
) -> Any:
    change = {
        "operation": "autoresearch",
        "title": "Tea",
        "files": [{"path": PAGE, "content": "# Tea\n\n## Origin\n"}],
        "sources": sources,
        "claims": [record],
    }
    async with connect(vault) as client:
        return await client.call_tool("preview_change", {"change": change})


SYNTHETIC = {"content_kind": "synthetic", "authority": "synthetic"}


@pytest.mark.parametrize(
    ("sources", "record"),
    [
        pytest.param([source(A)], claim(A), id="one good source"),
        pytest.param([source(A), source(B)], claim(A, B, risk="high"), id="two independent"),
        pytest.param([source(A)], claim(A, anchor="Origin"), id="existing heading"),
        pytest.param([], claim(assessment="unsupported"), id="honest about no evidence"),
        pytest.param(
            [source(A), source(B)], claim(A, against=B, assessment="contested"), id="disagreement"
        ),
    ],
)
async def test_sound_evidence_is_accepted(
    vault: Path, connect: Connect, sources: list[dict[str, Any]], record: dict[str, Any]
) -> None:
    result = await preview(vault, connect, sources, record)

    assert not result.is_error, result.content
    assert result.structured_content["ready"]


@pytest.mark.parametrize(
    ("sources", "record", "reason"),
    [
        pytest.param([], claim(), "fresh active support", id="no evidence"),
        pytest.param([source(A)], claim(A, risk="high"), "two independent", id="one, high risk"),
        pytest.param(
            [source(A, independence_key="x"), source(B, independence_key="x")],
            claim(A, B, risk="high"),
            "two independent",
            id="same publisher",
        ),
        pytest.param([source(A, **SYNTHETIC)], claim(A), "fresh active support", id="synthetic"),
        pytest.param(
            [source(A, review_status="rejected")], claim(A), "fresh active support", id="rejected"
        ),
        pytest.param(
            [source(A), source(B)], claim(A, against=B), "contradictory evidence", id="contradicted"
        ),
        pytest.param([source(A)], claim(A, anchor="Nowhere"), "anchor does not exist", id="anchor"),
        pytest.param([source(A)], claim(A, path="wiki/No.md"), "page does not exist", id="page"),
        pytest.param(
            [source(A, pages=["wiki/No.md"])], claim(A), "page does not exist", id="linked page"
        ),
    ],
)
async def test_weak_evidence_is_refused(
    vault: Path,
    connect: Connect,
    sources: list[dict[str, Any]],
    record: dict[str, Any],
    reason: str,
) -> None:
    result = await preview(vault, connect, sources, record)

    assert result.is_error
    assert reason in str(result.content)
    assert not (vault / PAGE).exists()
