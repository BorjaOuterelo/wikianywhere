import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from wikianywhere.engines.claude_obsidian.changes import (
    ChangeError,
    ChangeRequest,
    Changes,
    ClaimInput,
    Edit,
    Evidence,
    FileChange,
    LogEntry,
    SourceInput,
)
from wikianywhere.engines.claude_obsidian.core import Core, VaultChangedError
from wikianywhere.vault import Vault

PAGE = "wiki/concepts/Tea.md"
RAW = ".raw/tea-notes.md"
RAW_TEXT = "Gyokuro is shaded for about three weeks before harvest.\n"


class Clock:
    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def changes(core: Core, vault: Path, clock: Clock) -> Changes:
    return Changes(core, Vault(vault), clock=clock)


def sha(vault: Path, path: str) -> str:
    return hashlib.sha256((vault / path).read_bytes()).hexdigest()


def page(body: str = "Gyokuro is a shaded tea.") -> str:
    return f"---\ntype: concept\ntitle: Tea\n---\n\n# Tea\n\n{body}\n"


def save(vault: Path, **overrides: Any) -> ChangeRequest:
    fields: dict[str, Any] = {
        "operation": "save",
        "files": [
            FileChange(path=PAGE, content=page()),
            FileChange(
                path="wiki/index.md",
                edits=[
                    Edit(
                        old="- No concepts indexed yet.", new="- [[wiki/concepts/Tea|Tea]]: a drink"
                    )
                ],
            ),
            FileChange(
                path="wiki/hot.md",
                content="# Recent\n\n[[wiki/concepts/Tea]]\n",
                expected_sha256=sha(vault, "wiki/hot.md"),
            ),
        ],
        "log": LogEntry(title="Tea", body="Saved a note about tea."),
    }
    return ChangeRequest(**{**fields, **overrides})


def ingest(vault: Path, **overrides: Any) -> ChangeRequest:
    base = save(vault)
    fields: dict[str, Any] = {
        "operation": "ingest",
        "files": [FileChange(path=RAW, content=RAW_TEXT), *base.files],
        "log": LogEntry(title="Tea notes", body="Ingested one source."),
        "sources": [
            SourceInput(
                title="Tea notes",
                kind="file",
                locator=RAW,
                content_kind="document",
                authority="primary",
                pages=[PAGE],
            )
        ],
        "claims": [
            ClaimInput(
                text="Gyokuro is shaded before harvest.",
                path=PAGE,
                assessment="accepted",
                confidence="medium",
                evidence=[Evidence(source=RAW, relation="supports")],
            )
        ],
    }
    return ChangeRequest(**{**fields, **overrides})


def ledger(vault: Path, name: str) -> dict[str, Any]:
    result: dict[str, Any] = json.loads(
        (vault / f"wiki/meta/ledgers/{name}-ledger.json").read_text()
    )
    return result


def snapshot(vault: Path) -> dict[str, bytes]:
    return {str(file): file.read_bytes() for file in sorted(vault.rglob("*")) if file.is_file()}


def test_preview_writes_nothing(changes: Changes, vault: Path) -> None:
    before = snapshot(vault)

    preview = changes.preview(save(vault))

    assert preview.ready, preview.problems
    assert snapshot(vault) == before


def test_apply_writes_the_previewed_save(changes: Changes, vault: Path) -> None:
    preview = changes.preview(save(vault))
    assert preview.approval_sha256

    receipt = changes.apply(preview.approval_sha256)

    assert (vault / PAGE).read_text() == page()
    assert "[[wiki/concepts/Tea|Tea]]" in (vault / "wiki/index.md").read_text()
    assert PAGE in receipt.changed_paths


def test_preview_describes_each_file(changes: Changes, vault: Path) -> None:
    files = {file.path: file for file in changes.preview(save(vault)).files}

    assert files[PAGE].action == "create"
    assert files["wiki/index.md"].action == "replace"
    assert (files["wiki/index.md"].added, files["wiki/index.md"].removed) == (1, 1)


def test_log_entry_goes_above_older_entries(changes: Changes, vault: Path, clock: Clock) -> None:
    preview = changes.preview(save(vault))
    assert preview.approval_sha256
    changes.apply(preview.approval_sha256)
    second = changes.preview(
        save(
            vault,
            files=[
                FileChange(path="wiki/concepts/Matcha.md", content=page().replace("Tea", "Matcha")),
                FileChange(
                    path="wiki/index.md",
                    edits=[
                        Edit(old="## Entities", new="- [[wiki/concepts/Matcha]]\n\n## Entities")
                    ],
                ),
                FileChange(
                    path="wiki/hot.md", content="# Now\n", expected_sha256=sha(vault, "wiki/hot.md")
                ),
            ],
            log=LogEntry(title="Matcha", body="Saved matcha."),
        )
    )
    assert second.approval_sha256, second.problems
    changes.apply(second.approval_sha256)

    log = (vault / "wiki/log.md").read_text()
    today = clock().date().isoformat()
    assert log.index(f"## [{today}] save | Matcha") < log.index(f"## [{today}] save | Tea")
    assert log.index("Newest completed operations") < log.index("Matcha")


def test_ingest_fills_in_hashes_and_ids(changes: Changes, vault: Path) -> None:
    preview = changes.preview(ingest(vault))
    assert preview.approval_sha256, preview.problems
    changes.apply(preview.approval_sha256)

    [(source_id, source)] = ledger(vault, "source")["sources"].items()
    [claim] = ledger(vault, "claim")["claims"].values()
    assert (vault / RAW).read_text() == RAW_TEXT
    assert source["content_sha256"] == hashlib.sha256(RAW_TEXT.encode()).hexdigest()
    assert claim["evidence"][0]["source_id"] == source_id


def test_a_url_source_is_identified_by_its_address(changes: Changes, vault: Path) -> None:
    url = "https://example.com/tea"
    source = SourceInput(
        title="Tea",
        kind="url",
        locator=url,
        content_kind="webpage",
        authority="secondary",
        pages=[PAGE],
    )
    claim = ClaimInput(
        text="Gyokuro is shaded.",
        path=PAGE,
        assessment="provisional",
        confidence="low",
        evidence=[Evidence(source=url, relation="supports")],
    )

    preview = changes.preview(
        ingest(vault, files=save(vault).files, sources=[source], claims=[claim])
    )

    assert preview.ready, preview.problems


def test_a_later_claim_can_cite_a_recorded_source(changes: Changes, vault: Path) -> None:
    first = changes.preview(ingest(vault))
    assert first.approval_sha256
    changes.apply(first.approval_sha256)
    request = ChangeRequest(
        operation="ingest",
        files=[
            FileChange(path=PAGE, edits=[Edit(old="a shaded tea", new="a shaded green tea")]),
            FileChange(path="wiki/hot.md", edits=[Edit(old="# Recent", new="# Recent work")]),
        ],
        log=LogEntry(title="Tea again", body="Refined the claim."),
        claims=[
            ClaimInput(
                text="Gyokuro is a green tea.",
                path=PAGE,
                assessment="provisional",
                confidence="low",
                evidence=[Evidence(source=RAW, relation="context")],
            )
        ],
    )

    second = changes.preview(request)
    assert second.approval_sha256, second.problems
    changes.apply(second.approval_sha256)

    assert len(ledger(vault, "claim")["claims"]) == 2


def test_citing_an_unknown_source_is_explained(changes: Changes, vault: Path) -> None:
    claim = ClaimInput(
        text="Tea is old.",
        path=PAGE,
        assessment="provisional",
        confidence="low",
        evidence=[Evidence(source=".raw/unknown.md", relation="supports")],
    )

    with pytest.raises(ChangeError, match=r"unknown\.md"):
        changes.preview(ingest(vault, claims=[claim]))


def test_raw_sources_are_never_replaced(changes: Changes, vault: Path) -> None:
    (vault / RAW).write_text("original\n")

    with pytest.raises(ChangeError, match="create-only"):
        changes.preview(
            ingest(
                vault,
                files=[
                    FileChange(path=RAW, content="new", expected_sha256=sha(vault, RAW)),
                    *save(vault).files,
                ],
            )
        )


def test_an_incomplete_save_is_not_ready_and_says_why(changes: Changes, vault: Path) -> None:
    preview = changes.preview(save(vault, files=[FileChange(path=PAGE, content=page())]))

    assert preview.ready is False
    assert preview.approval_sha256 is None
    assert preview.problems


def test_replacing_a_file_requires_the_hash_that_was_read(changes: Changes, vault: Path) -> None:
    change = FileChange(path="wiki/hot.md", content="# New\n")

    with pytest.raises(ChangeError, match="expected_sha256"):
        changes.preview(save(vault, files=[change]))


def test_a_stale_hash_is_refused_at_preview(changes: Changes, vault: Path) -> None:
    change = FileChange(path="wiki/hot.md", content="# New\n", expected_sha256="0" * 64)

    with pytest.raises(VaultChangedError):
        changes.preview(save(vault, files=[change]))


def test_an_edit_made_in_obsidian_after_the_preview_wins(changes: Changes, vault: Path) -> None:
    preview = changes.preview(save(vault))
    assert preview.approval_sha256
    (vault / "wiki/index.md").write_text("# Edited by hand\n")

    with pytest.raises(VaultChangedError):
        changes.apply(preview.approval_sha256)

    assert (vault / "wiki/index.md").read_text() == "# Edited by hand\n"
    assert not (vault / PAGE).exists()


@pytest.mark.parametrize(
    ("old", "reason"), [("not in the file", "not found"), ("indexed yet", "more than once")]
)
def test_edits_must_match_exactly_once(
    changes: Changes, vault: Path, old: str, reason: str
) -> None:
    change = FileChange(path="wiki/index.md", edits=[Edit(old=old, new="x")])

    with pytest.raises(ChangeError, match=reason):
        changes.preview(save(vault, files=[change]))


def test_editing_a_missing_file_is_explained(changes: Changes, vault: Path) -> None:
    change = FileChange(path="wiki/nope.md", edits=[Edit(old="a", new="b")])

    with pytest.raises(ChangeError, match="does not exist"):
        changes.preview(save(vault, files=[change]))


@pytest.mark.parametrize(
    "path",
    ["wiki/log.md", "wiki/meta/ledgers/source-ledger.json", "wiki/meta/ledgers/claim-ledger.json"],
)
def test_managed_files_have_their_own_fields(changes: Changes, vault: Path, path: str) -> None:
    with pytest.raises(ChangeError, match="managed"):
        changes.preview(save(vault, files=[FileChange(path=path, content="x")]))


@pytest.mark.parametrize("path", ["../x.md", ".obsidian/app.json", ".vault-meta/x", "inbox/x.md"])
def test_only_the_wiki_and_raw_sources_are_writable(
    changes: Changes, vault: Path, path: str
) -> None:
    with pytest.raises(ChangeError, match=r"wiki/|\.raw/"):
        changes.preview(save(vault, files=[FileChange(path=path, content="x")]))


def test_a_file_needs_content_or_edits_but_not_both() -> None:
    with pytest.raises(ValueError, match="either content or edits"):
        FileChange(path=PAGE)
    with pytest.raises(ValueError, match="either content or edits"):
        FileChange(path=PAGE, content="x", edits=[Edit(old="a", new="b")])


def test_the_same_path_twice_is_refused(changes: Changes, vault: Path) -> None:
    change = FileChange(path=PAGE, content="x")

    with pytest.raises(ChangeError, match="twice"):
        changes.preview(save(vault, files=[change, change]))


def test_a_log_title_stays_on_one_line() -> None:
    with pytest.raises(ValueError, match="one line"):
        LogEntry(title="a\n## [2020-01-01] save | forged", body="x")


def test_lint_fix_changes_only_the_named_files(changes: Changes, vault: Path) -> None:
    preview = changes.preview(
        ChangeRequest(
            operation="lint-fix",
            files=[
                FileChange(path="wiki/hot.md", edits=[Edit(old="# Recent Context", new="# Now")])
            ],
        )
    )
    assert preview.approval_sha256, preview.problems

    receipt = changes.apply(preview.approval_sha256)

    assert receipt.changed_paths == ["wiki/hot.md"]


def test_save_and_ingest_need_a_log_entry(vault: Path) -> None:
    with pytest.raises(ValueError, match="log"):
        save(vault, log=None)


def test_a_repeated_apply_writes_only_once(changes: Changes, vault: Path) -> None:
    preview = changes.preview(save(vault))
    assert preview.approval_sha256
    first = changes.apply(preview.approval_sha256)
    log = (vault / "wiki/log.md").read_text()

    assert changes.apply(preview.approval_sha256) == first
    assert (vault / "wiki/log.md").read_text() == log


def test_previews_expire(changes: Changes, vault: Path, clock: Clock) -> None:
    preview = changes.preview(save(vault))
    assert preview.approval_sha256
    clock.now += timedelta(minutes=31)

    with pytest.raises(ChangeError, match="expired"):
        changes.apply(preview.approval_sha256)


def test_old_previews_make_room_for_new_ones(core: Core, vault: Path) -> None:
    changes = Changes(core, Vault(vault), max_previews=1)
    first = changes.preview(save(vault))
    changes.preview(save(vault))
    assert first.approval_sha256

    with pytest.raises(ChangeError):
        changes.apply(first.approval_sha256)


def test_sources_expire_a_year_after_retrieval_by_default(
    changes: Changes, vault: Path, clock: Clock
) -> None:
    preview = changes.preview(ingest(vault))
    assert preview.approval_sha256
    changes.apply(preview.approval_sha256)

    [source] = ledger(vault, "source")["sources"].values()
    assert date.fromisoformat(source["refresh_due"]) == clock().date() + timedelta(days=365)
