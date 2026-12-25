"""Plans wait for a yes, and are applied once."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from wikianywhere.engines.base import (
    Change,
    Engine,
    EngineError,
    FileSummary,
    Finding,
    Found,
    Overview,
    Passage,
    Plan,
    Receipt,
    Tool,
    new_change_id,
)
from wikianywhere.previews import Previews
from wikianywhere.wikis import Wiki


class Fake(Engine):
    """An engine that remembers what it was asked."""

    planned = Plan("one", [FileSummary("wiki/A.md", "create", 1)], payload="secret")
    applied: list[object]

    def __init__(self, wiki: Path, state: Path) -> None:
        super().__init__(wiki, state)
        self.applied = []

    def create(self) -> bool:
        return True

    def open(self) -> Overview:
        return Overview("", "", "")

    def search(self, query: str, limit: int) -> Found:
        return Found([Passage("wiki/A.md", query, 1)], [Passage("raw/B.md", query, 1)])

    def check(self) -> list[Finding]:
        return [Finding("bad", "raw/B.md", ""), Finding("bad", "wiki/A.md", "")]

    def plan(self, change: Change) -> Plan:
        return self.planned

    def apply(self, plan: Plan) -> Receipt:
        self.applied.append(plan.payload)
        return Receipt(plan.change_id, [file.path for file in plan.files])

    def tools(self) -> list[Tool]:
        return []


class Clock:
    now = datetime(2026, 12, 25, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def engine(tmp_path: Path) -> Fake:
    return Fake(tmp_path / "wiki", tmp_path / "state")


def test_applying_twice_returns_the_first_receipt(engine: Fake) -> None:
    previews = Previews(engine)
    previews.hold(engine.planned)

    assert previews.apply("one") == previews.apply("one") == Receipt("one", ["wiki/A.md"])
    assert engine.applied == ["secret"]


def test_a_preview_expires_after_30_minutes(engine: Fake) -> None:
    clock = Clock()
    previews = Previews(engine, clock=clock)
    previews.hold(engine.planned)
    clock.now += timedelta(minutes=31)

    with pytest.raises(EngineError, match="expired"):
        previews.apply("one")
    assert engine.applied == []


def test_a_receipt_outlives_its_preview(engine: Fake) -> None:
    clock = Clock()
    previews = Previews(engine, clock=clock)
    previews.hold(engine.planned)
    first = previews.apply("one")
    clock.now += timedelta(minutes=31)

    assert previews.apply("one") == first


def test_old_previews_make_room_for_new_ones(engine: Fake) -> None:
    previews = Previews(engine, limit=1)
    previews.hold(engine.planned)
    previews.hold(Plan("two", []))

    with pytest.raises(EngineError, match="no such preview"):
        previews.apply("one")


def test_a_plan_with_problems_cant_be_applied(engine: Fake) -> None:
    previews = Previews(engine)
    preview = previews.hold(Plan("one", [], ["a problem"]))

    assert (preview.ready, preview.change_id, preview.problems) == (False, None, ["a problem"])
    with pytest.raises(EngineError):
        previews.apply("one")


@pytest.mark.parametrize(
    "path", [".obsidian/app.json", "inbox/a.md", "wiki/../../x", "/etc/passwd", "wiki/.hidden/a.md"]
)
def test_a_plan_outside_the_writable_folders_is_refused(engine: Fake, path: str) -> None:
    with pytest.raises(EngineError, match="can't be changed"):
        Wiki(engine).hold(Plan("one", [FileSummary(path, "replace")]))


def test_folders_that_arent_shared_stay_hidden(engine: Fake) -> None:
    wiki = Wiki(engine, folders=("wiki",))

    assert wiki.search("x", 5).sources == []
    assert [finding.path for finding in wiki.check()] == ["wiki/A.md"]
    with pytest.raises(EngineError):
        wiki.hold(Plan("one", [FileSummary("raw/B.md", "create")]))
    with pytest.raises(EngineError):
        wiki.hold(Plan("one", [FileSummary("wiki/A.md", "create", source="inbox/secret.md")]))


def test_a_change_id_can_be_read() -> None:
    day = datetime(2026, 12, 25, tzinfo=UTC)

    name = new_change_id("Cámara: new brake pads for the gravel bike", day)

    assert name.startswith("2026-12-25-camara-new-brake-pads-for-")
    assert len(name) == len("2026-12-25-camara-new-brake-pads-for-") + 4
    assert new_change_id("ブレーキ", day) != new_change_id("ブレーキ", day)


def test_undo_is_off_until_an_engine_defines_it(engine: Fake) -> None:
    class Undoing(Fake):
        def undo(self, change_id: str | None) -> Plan:
            return self.planned

    assert (Fake.can_undo, Undoing.can_undo) == (False, True)


def test_an_engine_without_a_required_method_cant_be_made(tmp_path: Path) -> None:
    class Incomplete(Engine):
        pass

    with pytest.raises(TypeError, match="abstract"):
        Incomplete(tmp_path, tmp_path)  # type: ignore[abstract]
