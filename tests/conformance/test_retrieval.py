"""Search must rank exactly as upstream does on its frozen, labeled queries."""

import shutil
from pathlib import Path

import pytest

from tests.conformance.conftest import FIXTURES, UPSTREAM, Connect, package

pytestmark = pytest.mark.anyio

QUALITY = FIXTURES / "retrieval-quality"


async def test_search_matches_upstream_on_its_labeled_queries(
    vault: Path, connect: Connect
) -> None:
    evaluator = package("retrieval_eval")
    shutil.copytree(QUALITY / "pages", vault / "wiki", dirs_exist_ok=True)
    queries, _ = evaluator.load_queries(QUALITY / "queries.json")
    ours: dict[str, list[str]] = {}
    async with connect(vault) as client:
        for item in queries:
            result = await client.call_tool("search_wiki", {"query": item["query"], "limit": 10})
            assert result.structured_content, result.content
            pages = [passage["path"] for passage in result.structured_content["result"]]
            ours[item["id"]] = list(dict.fromkeys(pages))

    # Upstream's evaluator reads the index that our server built.
    report = evaluator.run_quality(vault, QUALITY / "queries.json", UPSTREAM)

    assert ours == {row["id"]: row["ranked_pages"] for row in report["per_query"]}
    assert report["scored_answerable_query_count"] == 11
    assert report["metrics"]["recall_at_10"]["value"] >= 10 / 11


async def test_search_sees_a_page_that_changed_after_indexing(
    vault: Path, connect: Connect
) -> None:
    """Upstream only skips the stale passage. A server must also find the new text."""
    shutil.copytree(QUALITY / "pages", vault / "wiki", dirs_exist_ok=True)
    async with connect(vault) as client:
        await client.call_tool("search_wiki", {"query": "mirror"})
        shutil.copytree(QUALITY / "post-index", vault / "wiki", dirs_exist_ok=True)
        result = await client.call_tool("search_wiki", {"query": "mirror", "limit": 10})

    assert result.structured_content
    passages = [
        p for p in result.structured_content["result"] if p["path"].endswith("/Old mirror.md")
    ]
    current = (vault / "wiki/concepts/Old mirror.md").read_text()
    assert passages
    assert all(passage["text"].strip() in current for passage in passages)
