"""A change happens completely or not at all, whatever interrupts it."""

import errno
import json
import os
import shutil
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from wikianywhere.engines.base import EngineError, PageChangedError
from wikianywhere.engines.plain.journal import Journal, Step

OLD = {"wiki/A.md": b"old a", "wiki/B.md": b"old b", "wiki/files/c.png": b"\x89PNG\x00"}
NEW = {"wiki/A.md": b"new a", "wiki/new/D.md": b"new d", "raw/c.png": b"\x89PNG\x00"}
STEPS = [
    Step("wiki/A.md", b"old a", b"new a"),
    Step("wiki/new/D.md", None, b"new d"),
    Step("raw/c.png", None, OLD["wiki/files/c.png"]),
    Step("wiki/files/c.png", OLD["wiki/files/c.png"], None),
    Step("wiki/B.md", b"old b", None),
]
CALLS = ("open", "write", "fsync", "rename", "unlink", "mkdir")


class PowerCutError(BaseException):
    """Nothing in the code may catch this."""


class Clock:
    now = datetime(2026, 12, 25, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def wiki(tmp_path: Path) -> Path:
    return make(tmp_path / "vault")


def make(root: Path) -> Path:
    for path, data in OLD.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(data)
    return root


def files(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


def write(journal: Journal, name: str = "one", steps: list[Step] | None = None) -> None:
    journal.write(name, "A title", lambda: STEPS if steps is None else steps)


def count(monkeypatch: pytest.MonkeyPatch, names: tuple[str, ...], stop_at: int = -1) -> list[str]:
    """Record the calls of `os`, and cut the power at one of them.

    Another test may have left a change that settles in the background. It doesn't count.
    """
    made: list[str] = []
    this_test = threading.get_ident()

    def watch(name: str) -> Callable[..., Any]:
        original = getattr(os, name)

        def call(*arguments: Any, **options: Any) -> Any:
            if threading.get_ident() != this_test:
                return original(*arguments, **options)
            if len(made) == stop_at:
                raise PowerCutError(name)
            made.append(name)
            return original(*arguments, **options)

        return call

    for name in names:
        monkeypatch.setattr(os, name, watch(name))
    return made


def test_a_change_creates_replaces_and_deletes(wiki: Path, tmp_path: Path) -> None:
    receipt = Journal(wiki, tmp_path / "state").write("one", "A title", lambda: STEPS)

    assert files(wiki) == NEW
    assert receipt.change_id == "one"
    assert receipt.paths == [step.path for step in STEPS]


def test_a_stopped_change_is_complete_or_absent(tmp_path: Path) -> None:
    outcomes = []
    stop_at = 0
    while True:
        root, state = make(tmp_path / f"{stop_at}/vault"), tmp_path / f"{stop_at}/state"
        journal = Journal(root, state)
        with pytest.MonkeyPatch.context() as patch:
            made = count(patch, CALLS, stop_at)
            try:
                write(journal)
            except PowerCutError:
                pass
            else:
                break
        assert len(made) == stop_at
        Journal(root, state).recover()
        outcomes.append(files(root))
        assert outcomes[-1] in (OLD, NEW), f"stopped at call {stop_at}"
        stop_at += 1

    assert stop_at > 15
    assert outcomes[0] == OLD
    assert outcomes[-1] == NEW
    assert outcomes == sorted(outcomes, key=lambda outcome: outcome == NEW)


def test_a_recovery_that_is_stopped_can_be_repeated(tmp_path: Path) -> None:
    prepared, state = half_done(tmp_path / "first")
    stop_at = 0
    while True:
        root = Path(shutil.copytree(prepared, tmp_path / f"{stop_at}/vault"))
        own = Path(shutil.copytree(state, tmp_path / f"{stop_at}/state"))
        with pytest.MonkeyPatch.context() as patch:
            count(patch, CALLS, stop_at)
            try:
                Journal(root, own).recover()
            except PowerCutError:
                pass
            else:
                break
        Journal(root, own).recover()
        assert files(root) == NEW
        stop_at += 1
    assert stop_at > 5


def half_done(folder: Path) -> tuple[Path, Path]:
    """Return a wiki where the power went out after the change was recorded."""
    root, state = make(folder / "vault"), folder / "state"
    with pytest.MonkeyPatch.context() as patch:
        original = os.rename
        renamed: list[object] = []

        def stop_second(*arguments: Any, **options: Any) -> None:
            if renamed:
                raise PowerCutError
            renamed.append(arguments)
            original(*arguments, **options)

        patch.setattr(os, "rename", stop_second)
        with pytest.raises(PowerCutError):
            write(Journal(root, state))
    assert files(root) not in (OLD, NEW)
    return root, state


def test_the_next_change_finishes_the_one_before(tmp_path: Path) -> None:
    root, state = half_done(tmp_path)

    write(Journal(root, state), "two", [Step("wiki/E.md", None, b"e")])

    assert files(root) == {**NEW, "wiki/E.md": b"e"}


def test_a_damaged_record_counts_as_absent(wiki: Path, tmp_path: Path) -> None:
    state = tmp_path / "state"
    write(Journal(wiki, state))
    [record] = state.glob("history/*.json")
    record.write_bytes(record.read_bytes()[:-20])
    shutil.rmtree(wiki)
    make(wiki)

    assert Journal(wiki, state).recover() == []
    assert files(wiki) == OLD


def test_an_empty_file_after_a_power_cut_is_restored(wiki: Path, tmp_path: Path) -> None:
    write(Journal(wiki, tmp_path / "state"))
    (wiki / "wiki/A.md").write_bytes(b"")

    Journal(wiki, tmp_path / "state").recover()

    assert files(wiki) == NEW


def test_a_page_edited_after_the_stop_is_kept(tmp_path: Path) -> None:
    root, state = half_done(tmp_path)
    (root / "wiki/A.md").write_bytes(b"mine")

    assert Journal(root, state).recover() == ["wiki/A.md"]
    assert files(root) == {**NEW, "wiki/A.md": b"mine"}
    assert Journal(root, state).recover() == []


def test_two_unfinished_changes_end_with_the_last(wiki: Path, tmp_path: Path) -> None:
    journal = Journal(wiki, tmp_path / "state")
    write(journal, "one", [Step("wiki/A.md", b"old a", b"x")])
    write(journal, "two", [Step("wiki/A.md", b"x", b"old a")])

    assert Journal(wiki, tmp_path / "state").recover() == []
    assert files(wiki) == OLD


def test_a_file_that_changed_stops_everything(wiki: Path, tmp_path: Path) -> None:
    (wiki / "wiki/B.md").write_bytes(b"mine")
    before = files(wiki)

    with pytest.raises(PageChangedError, match=r"wiki/B\.md"):
        write(Journal(wiki, tmp_path / "state"))
    assert files(wiki) == before
    assert Journal(wiki, tmp_path / "state").past() == []


@pytest.mark.parametrize("number", [1, 20])
def test_the_disk_is_waited_for_once(
    wiki: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, number: int
) -> None:
    journal = Journal(wiki, tmp_path / "state")
    write(journal, "first", [])
    made = count(monkeypatch, ("fsync",))

    write(journal, "one", [Step(f"wiki/{n}.md", None, b"x") for n in range(number)])

    assert len(made) == 2  # the record, and the folder that names it


def test_a_full_disk_leaves_the_old_pages(
    wiki: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fail(monkeypatch, "write", errno.ENOSPC)

    with pytest.raises(EngineError, match="full"):
        write(Journal(wiki, tmp_path / "state"))
    monkeypatch.undo()

    assert files(wiki) == OLD
    assert Journal(wiki, tmp_path / "state").recover() == []
    assert files(wiki) == OLD


def test_a_disk_that_fills_up_halfway_finishes_later(
    wiki: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fail(monkeypatch, "write", errno.ENOSPC, after=2)
    journal = Journal(wiki, tmp_path / "state")

    with pytest.raises(EngineError, match="finish"):
        write(journal)
    monkeypatch.undo()
    write(journal)  # Claude asks for the same change again.

    assert files(wiki) == NEW


def test_a_failure_halfway_is_taken_back(
    wiki: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = os.rename
    calls: list[None] = []

    def fail_once(*arguments: Any, **options: Any) -> None:
        calls.append(None)
        if len(calls) == 2:
            raise OSError(errno.EIO, "broken")
        original(*arguments, **options)

    monkeypatch.setattr(os, "rename", fail_once)
    journal = Journal(wiki, tmp_path / "state")

    with pytest.raises(EngineError, match="nothing was written"):
        write(journal)
    assert files(wiki) == OLD
    assert journal.past() == []


def fail(monkeypatch: pytest.MonkeyPatch, name: str, code: int, after: int = 0) -> None:
    original = getattr(os, name)
    calls: list[None] = []

    def call(*arguments: Any, **options: Any) -> Any:
        calls.append(None)
        if len(calls) > after:
            raise OSError(code, os.strerror(code))
        return original(*arguments, **options)

    monkeypatch.setattr(os, name, call)


@pytest.mark.parametrize("folder", ["vault/wiki", "state"])
def test_a_read_only_folder_is_explained(tmp_path: Path, folder: str) -> None:
    root = make(tmp_path / "vault")
    (tmp_path / "state").mkdir()
    (tmp_path / folder).chmod(0o500)
    try:
        with pytest.raises(EngineError, match=str(os.getuid())) as refused:
            write(Journal(root, tmp_path / "state"))
        assert str(tmp_path) not in str(refused.value)
        assert files(root)["wiki/A.md"] == b"old a"
        assert Journal(root, tmp_path / "state").past() == []
    finally:
        (tmp_path / folder).chmod(0o700)


def test_the_same_change_id_isnt_written_twice(wiki: Path, tmp_path: Path) -> None:
    journal = Journal(wiki, tmp_path / "state")
    first = journal.write("one", "A title", lambda: STEPS)
    (wiki / "wiki/A.md").write_bytes(b"mine")

    assert journal.write("one", "A title", lambda: STEPS) == first
    assert files(wiki)["wiki/A.md"] == b"mine"


def test_a_link_is_never_followed(wiki: Path, tmp_path: Path) -> None:
    (tmp_path / "outside").mkdir()
    (wiki / "wiki/linked").symlink_to(tmp_path / "outside")

    with pytest.raises(EngineError):
        write(Journal(wiki, tmp_path / "state"), steps=[Step("wiki/linked/x.md", None, b"x")])
    assert files(tmp_path / "outside") == {}


def test_the_mode_of_a_file_is_kept(wiki: Path, tmp_path: Path) -> None:
    (wiki / "wiki/A.md").chmod(0o640)

    write(Journal(wiki, tmp_path / "state"))

    assert (wiki / "wiki/A.md").stat().st_mode & 0o777 == 0o640


def test_history_is_private(wiki: Path, tmp_path: Path) -> None:
    write(Journal(wiki, tmp_path / "state"))

    [record] = (tmp_path / "state").glob("history/*.json")
    assert record.stat().st_mode & 0o077 == 0
    assert record.parent.stat().st_mode & 0o077 == 0


def test_the_past_can_be_read(wiki: Path, tmp_path: Path) -> None:
    clock = Clock()
    journal = Journal(wiki, tmp_path / "state", clock=clock)
    write(journal)
    clock.now += timedelta(hours=1)
    write(journal, "two", [Step("wiki/A.md", b"new a", b"newer")])

    past = journal.past()
    assert [change.change_id for change in past] == ["two", "one"]
    assert past[0].when == "2026-12-25T01:00:00+00:00"
    assert past[0].title == "A title"
    latest, steps = journal.steps(None)
    assert (latest.change_id, steps) == ("two", [Step("wiki/A.md", b"new a", b"newer")])
    assert journal.steps("one")[1] == STEPS
    assert [change.change_id for change in journal.past(1)] == ["two"]


@pytest.mark.parametrize("name", ["nope", "../one", "", "a/b"])
def test_an_unknown_change_is_explained(wiki: Path, tmp_path: Path, name: str) -> None:
    journal = Journal(wiki, tmp_path / "state")
    write(journal)

    with pytest.raises(EngineError, match="no change"):
        journal.steps(name)


def test_without_history_there_is_nothing_to_undo(wiki: Path, tmp_path: Path) -> None:
    with pytest.raises(EngineError, match="no history"):
        Journal(wiki, tmp_path / "state").steps(None)


def test_history_older_than_90_days_is_pruned(wiki: Path, tmp_path: Path) -> None:
    clock = Clock()
    journal = Journal(wiki, tmp_path / "state", clock=clock)
    write(journal, "a1", [Step("wiki/A.md", b"old a", b"1")])
    write(journal, "a2", [Step("wiki/A.md", b"1", b"2")])
    write(journal, "b1", [Step("wiki/B.md", b"old b", b"1")])
    clock.now += timedelta(days=91)
    write(journal, "a3", [Step("wiki/A.md", b"2", b"3")])

    journal.settle()

    # b1 is old, but nothing newer remembers that page.
    assert {change.change_id for change in journal.past()} == {"b1", "a3"}


def test_a_settled_change_is_not_looked_at_again(
    wiki: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    journal = Journal(wiki, tmp_path / "state")
    write(journal)
    made = count(monkeypatch, ("fsync",))
    journal.settle()
    assert len(made) >= 3
    monkeypatch.undo()
    (wiki / "wiki/A.md").write_bytes(b"old a")  # The owner prefers the old text.

    assert Journal(wiki, tmp_path / "state").recover() == []
    assert files(wiki)["wiki/A.md"] == b"old a"


def test_equal_contents_are_stored_once(wiki: Path, tmp_path: Path) -> None:
    data = b"x" * 90_000
    (wiki / "wiki/files/big.pdf").write_bytes(data)
    steps = [Step("raw/big.pdf", None, data), Step("wiki/files/big.pdf", data, None)]

    write(Journal(wiki, tmp_path / "state"), steps=steps)

    [record] = (tmp_path / "state").glob("history/*.json")
    assert record.stat().st_size < 1.5 * len(data)
    assert json.loads(record.read_text().splitlines()[1])["title"] == "A title"


def test_closing_settles_what_was_just_written(wiki: Path, tmp_path: Path) -> None:
    journal = Journal(wiki, tmp_path / "state")
    before = files(wiki)
    write(journal)
    journal.settle_soon()

    journal.close()
    for path, data in before.items():  # The owner takes everything back by hand.
        (wiki / path).write_bytes(data)
    now = files(wiki)

    assert Journal(wiki, tmp_path / "state").recover() == []
    assert files(wiki) == now


@pytest.mark.parametrize("became", ["folder", "link"])
def test_a_page_that_became_something_else_is_left_alone(
    wiki: Path, tmp_path: Path, became: str
) -> None:
    state = tmp_path / "state"
    journal = Journal(wiki, state)
    journal.write("one", "One", lambda: [Step("wiki/new.md", None, b"new")])
    (wiki / "wiki/new.md").unlink()
    if became == "folder":
        (wiki / "wiki/new.md").mkdir()
    else:
        (wiki / "wiki/new.md").symlink_to("elsewhere")

    again = Journal(wiki, state)

    assert again.recover() == ["wiki/new.md"]
    again.write("two", "Two", lambda: [Step("wiki/other.md", None, b"other")])


@pytest.mark.skipif(os.geteuid() == 0, reason="root may open everything")
def test_a_page_that_cant_be_opened_is_named(wiki: Path, tmp_path: Path) -> None:
    Journal(wiki, tmp_path / "state").write(
        "one", "One", lambda: [Step("wiki/new.md", None, b"new")]
    )
    (wiki / "wiki/new.md").chmod(0o000)

    with pytest.raises(EngineError, match=r"wiki/new\.md"):
        Journal(wiki, tmp_path / "state").recover()
