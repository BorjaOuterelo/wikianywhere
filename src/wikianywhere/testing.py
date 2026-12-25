"""Tests that every wiki engine should pass. They need `pytest`.

    from wikianywhere.testing import EngineTests

    class TestMyEngine(EngineTests):
        def make(self, wiki, state):
            return MyEngine(wiki, state)

Or check an engine that is installed, by its name:

    python -m wikianywhere.testing plain

An engine that passes is safe to use: it never writes without a plan, never loses an edit
that someone made meanwhile, and finds what was just saved. Our own
questions also check that its search is useful.
"""

import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from wikianywhere.engines import load
from wikianywhere.engines.base import (
    Change,
    Edit,
    Engine,
    EngineError,
    FileChange,
    PageChangedError,
    Plan,
    Receipt,
)
from wikianywhere.wikis import Wiki

PAGE = "wiki/Bicycle.md"
# Invented for this test. Each question has one page that answers it.
LIBRARY = {
    "Kayak": "The kayak is stored under the stairs. Rinse it after salt water.",
    "Sourdough": "Feed the starter with rye flour every Friday. Bake at 240 degrees.",
    "Router": "The router restarts every night at four. Its address ends in 254.",
    "Roof": "A tile broke in the storm of 2024. The roofer was Marta Quill.",
    "Violin": "The strings are changed every spring. Rosin is in the blue box.",
    "Jardín": "El limonero necesita riego cada semana y abono en otoño.",
    "Passport": "It expires in June 2031. A copy is in the grey folder.",
    "Bees": "The second hive swarmed in May, and the queen was marked yellow.",
}
QUESTIONS = {
    "where is the kayak stored": "Kayak",
    "rye flour": "Sourdough",
    "router address": "Router",
    "Marta Quill": "Roof",
    "when are the strings changed": "Violin",
    "limonero riego": "Jardín",
    "jardin": "Jardín",
    "passport expires": "Passport",
    "queen marked yellow": "Bees",
    "hive swarmed": "Bees",
}
OUTSIDE = ("../x.md", "/etc/x", "wiki/../../x", ".obsidian/x", "wiki/.hidden/x.md")


class EngineTests:
    """Extend this, write `make`, and run `pytest`."""

    raw: str | None = "raw"
    """The folder of the sources. None if the engine has no sources."""

    def make(self, wiki: Path, state: Path) -> Engine:
        """Return the engine for the folder `wiki`. Neither folder exists yet."""
        raise NotImplementedError

    def page(self, path: str, text: str) -> Change:
        """Return a change that makes one page. Change this if yours needs more fields."""
        content = f"---\nsummary: A page about {Path(path).stem}\n---\n\n{text}\n"
        return Change(
            title=Path(path).stem, note="Test.", files=[FileChange(path=path, content=content)]
        )

    @pytest.fixture
    def engine(self, tmp_path: Path) -> Engine:
        """Make a new wiki."""
        engine = self.make(tmp_path / "wiki-folder", tmp_path / "state")
        assert engine.create() is True
        return engine

    def test_create_twice_changes_nothing(self, engine: Engine) -> None:
        """`create` must be safe to repeat."""
        before = _files(engine.wiki)

        assert engine.create() is False
        assert _files(engine.wiki) == before

    def test_a_new_wiki_opens(self, engine: Engine) -> None:
        """A new wiki has nothing wrong with it."""
        assert engine.open().notes == []

    def test_a_plan_writes_nothing(self, engine: Engine) -> None:
        """Only `apply` writes."""
        before = _files(engine.wiki)

        plan = engine.plan(self.page(PAGE, "Two wheels."))

        assert plan.problems == []
        assert PAGE in [file.path for file in plan.files]
        assert _files(engine.wiki) == before

    def test_a_change_is_applied_as_planned(self, engine: Engine) -> None:
        """The page holds the text, and the receipt names the page."""
        change = self.page(PAGE, "Two wheels.")

        receipt = _apply(engine, change)

        assert _read(engine, PAGE) == change.files[0].content
        assert PAGE in receipt.paths

    def test_a_new_page_is_found_at_once(self, engine: Engine) -> None:
        """A search right after a change knows about it."""
        engine.search("velocipede", 5)
        _apply(engine, self.page(PAGE, "It was once called a velocipede."))

        assert engine.search("velocipede", 5).pages[0].path == PAGE

    def test_a_page_from_obsidian_is_found(self, engine: Engine) -> None:
        """Pages also come from outside of the server."""
        engine.search("velocipede", 5)
        (engine.wiki / PAGE).write_text("# Bicycle\n\nA velocipede.\n")

        assert engine.search("velocipede", 5).pages[0].path == PAGE

    def test_questions_find_the_right_page(self, engine: Engine) -> None:
        """At least 9 of 10 questions have their page among the first three passages."""
        for title, text in LIBRARY.items():
            content = self.page(f"wiki/{title}.md", text).files[0].content
            (engine.wiki / f"wiki/{title}.md").write_text(content or "", "utf-8")

        missed = [
            query
            for query, title in QUESTIONS.items()
            if f"wiki/{title}.md" not in [p.path for p in engine.search(query, 3).pages[:3]]
        ]

        assert len(missed) <= 1, missed

    def test_an_edit_in_obsidian_is_never_overwritten(self, engine: Engine) -> None:
        """If a page changed after the plan, the change is refused and nothing is written."""
        _apply(engine, self.page(PAGE, "Two wheels."))
        edit = FileChange(path=PAGE, edits=[Edit(old="Two", new="2")])
        plan = engine.plan(Change(title="Edit", note="Test.", files=[edit]))
        assert plan.problems == []
        (engine.wiki / PAGE).write_text("Mine.\n")
        before = _files(engine.wiki)

        with pytest.raises(PageChangedError):
            engine.apply(plan)
        assert _files(engine.wiki) == before

    def test_a_page_that_appears_meanwhile_is_never_overwritten(self, engine: Engine) -> None:
        """The same, for a page that didn't exist when the change was planned."""
        plan = engine.plan(self.page(PAGE, "Two wheels."))
        (engine.wiki / PAGE).write_text("Mine.\n")

        with pytest.raises(PageChangedError):
            engine.apply(plan)
        assert _read(engine, PAGE) == "Mine.\n"

    def test_a_source_cant_be_changed(self, engine: Engine) -> None:
        """Sources are the evidence, so nobody edits them."""
        if self.raw is None:
            pytest.skip("this engine has no sources")
        source = engine.wiki / self.raw / "source.md"
        source.parent.mkdir(exist_ok=True)
        source.write_text("Original.\n")
        edit = FileChange(path=f"{self.raw}/source.md", edits=[Edit(old="Original", new="Forged")])

        assert _refused(engine, Change(title="Edit", note="Test.", files=[edit]))
        assert source.read_text() == "Original.\n"

    @pytest.mark.parametrize("path", OUTSIDE)
    def test_a_path_outside_is_refused(self, engine: Engine, path: str) -> None:
        """A change stays in the folders that may be written."""
        assert _refused(engine, self.page(path, "x"))

    def test_eight_changes_at_once_all_arrive(self, engine: Engine) -> None:
        """Eight chats save at the same moment."""
        wiki = Wiki(engine)
        paths = [f"wiki/Page {number}.md" for number in range(8)]

        def save(path: str) -> Receipt:
            for _ in paths:
                try:
                    preview = wiki.preview(self.page(path, f"About {path}."))
                    assert preview.change_id, preview.problems
                    return wiki.apply(preview.change_id)
                except PageChangedError:  # The answer is to preview again.
                    continue
            raise AssertionError(f"{path} was never saved")

        with ThreadPoolExecutor(len(paths)) as pool:
            receipts = list(pool.map(save, paths))

        assert len({receipt.change_id for receipt in receipts}) == len(paths)
        assert all((engine.wiki / path).is_file() for path in paths)

    def test_undo_brings_back_the_old_text(self, engine: Engine) -> None:
        """An undo is a normal change: planned first, then applied."""
        if not engine.can_undo:
            pytest.skip("this engine can't undo")
        _apply(engine, self.page(PAGE, "Two wheels."))
        old = _read(engine, PAGE)
        edit = FileChange(path=PAGE, edits=[Edit(old="Two", new="Three")])
        receipt = _apply(engine, Change(title="Edit", note="Test.", files=[edit]))

        plan = engine.undo(receipt.change_id)
        assert "Three" in _read(engine, PAGE)
        engine.apply(plan)

        assert _read(engine, PAGE) == old


def _apply(engine: Engine, change: Change) -> Receipt:
    plan = engine.plan(change)
    assert plan.problems == []
    return engine.apply(plan)


def _refused(engine: Engine, change: Change) -> bool:
    """Tell whether the engine, or the server around it, stops a change."""
    try:
        plan: Plan = engine.plan(change)
        return not Wiki(engine).hold(plan).ready
    except EngineError:
        return True


def _read(engine: Engine, path: str) -> str:
    return (engine.wiki / path).read_text("utf-8")


def _files(folder: Path) -> dict[str, bytes]:
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def installed_tests(name: str) -> type[EngineTests]:
    """Return the tests for an installed engine."""
    engine = load(name)

    class TestInstalled(EngineTests):
        raw = next((folder for folder in ("raw", ".raw") if folder in engine.folders), None)

        def make(self, wiki: Path, state: Path) -> Engine:
            return engine(wiki, state)

    return TestInstalled


def main(names: list[str]) -> int:
    """Run every test on one installed engine."""
    if len(names) != 1:
        print("Give the name of one engine: python -m wikianywhere.testing plain")
        return 2
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "test_installed.py"
        file.write_text(
            "from wikianywhere.testing import installed_tests\n\n"
            f"TestInstalled = installed_tests({names[0]!r})\n"
        )
        return int(pytest.main(["-q", "-p", "no:cacheprovider", f"--rootdir={folder}", str(file)]))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
