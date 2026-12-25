"""The shared tests, and one of our own for each engine."""

from pathlib import Path

from wiki_example import ExampleEngine
from wiki_example.exact import ExactEngine

from wikianywhere.testing import EngineTests


class TestExample(EngineTests):
    raw = None  # It has no sources.

    def make(self, wiki: Path, state: Path) -> ExampleEngine:
        return ExampleEngine(wiki, state)

    def test_an_empty_page_is_found(self, engine: ExampleEngine) -> None:
        (engine.wiki / "wiki/Empty.md").touch()

        assert [finding.path for finding in engine.check()] == ["wiki/Empty.md"]


class TestExact(EngineTests):
    def make(self, wiki: Path, state: Path) -> ExactEngine:
        return ExactEngine(wiki, state)

    def test_an_exact_phrase_comes_first(self, engine: ExactEngine) -> None:
        (engine.wiki / "wiki/Tea.md").write_text("Tea, tea and more tea. The cup is green.")
        (engine.wiki / "wiki/Cup.md").write_text("A cup of some very ordinary green tea.")

        assert engine.search("green tea", 5).pages[0].path == "wiki/Cup.md"
