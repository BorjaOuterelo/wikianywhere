"""Our engines pass the shared tests, and broken engines don't."""

import shutil
from pathlib import Path

import pytest

from wikianywhere.engines.base import Change, Engine, Found, PageChangedError, Plan, Receipt
from wikianywhere.engines.claude_obsidian import ClaudeObsidianEngine
from wikianywhere.testing import EngineTests


class TestClaudeObsidian(EngineTests):
    raw = ".raw"

    def make(self, wiki: Path, state: Path) -> Engine:
        return ClaudeObsidianEngine(wiki, state, refresh_delay=None)


class WritesWhilePlanning(ClaudeObsidianEngine):
    def plan(self, change: Change) -> Plan:
        plan = super().plan(change)
        (self.wiki / "wiki/draft.md").write_text("x")
        return plan


class IgnoresEditsFromOutside(ClaudeObsidianEngine):
    def apply(self, plan: Plan) -> Receipt:
        try:
            return super().apply(plan)
        except PageChangedError:
            (self.wiki / plan.files[0].path).write_text("Mine is better.\n")
            return Receipt(plan.change_id, [plan.files[0].path])


class SearchesAnOldIndex(ClaudeObsidianEngine):
    old: Found | None = None

    def search(self, query: str, limit: int) -> Found:
        self.old = self.old or super().search(query, limit)
        return self.old


BROKEN: list[tuple[type[ClaudeObsidianEngine], str]] = [
    (WritesWhilePlanning, "test_a_plan_writes_nothing"),
    (IgnoresEditsFromOutside, "test_an_edit_in_obsidian_is_never_overwritten"),
    (SearchesAnOldIndex, "test_a_new_page_is_found_at_once"),
]


@pytest.mark.parametrize(("broken", "test"), BROKEN)
def test_the_shared_tests_catch_broken_engines(
    broken: type[ClaudeObsidianEngine],
    test: str,
    seed_vault: Path,
    tmp_path: Path,
) -> None:
    good, bad = tmp_path / "good", tmp_path / "bad"
    shutil.copytree(seed_vault, good)
    shutil.copytree(seed_vault, bad)
    run = getattr(TestClaudeObsidian(), test)

    run(ClaudeObsidianEngine(good, tmp_path, refresh_delay=None))
    with pytest.raises((AssertionError, IndexError, pytest.fail.Exception)):
        run(broken(bad, tmp_path, refresh_delay=None))
