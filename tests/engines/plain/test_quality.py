"""Search quality on the questions that claude-obsidian labeled for its own search."""

import json
import shutil
from pathlib import Path

from wikianywhere.engines.plain.index import SearchIndex

QUESTIONS = Path(__file__).parents[3] / ("vendor/claude-obsidian/tests/fixtures/retrieval-quality")


def test_the_right_page_is_first_for_10_of_11_questions(tmp_path: Path) -> None:
    shutil.copytree(QUESTIONS / "pages", tmp_path / "vault/wiki")
    index = SearchIndex(tmp_path / "vault", tmp_path / "state")
    missed = []
    answerable = 0
    for item in json.loads((QUESTIONS / "queries.json").read_text())["queries"]:
        if item["expected_pages"]:
            answerable += 1
            first = [passage.path for passage in index.search(item["query"], 5).pages][:1]
            if not set(first) & set(item["expected_pages"]):
                missed.append(item["id"])

    assert answerable == 11
    # It means "tired" where the page says so in other words. Words are all we match.
    assert missed == ["semantic-synonym"]
