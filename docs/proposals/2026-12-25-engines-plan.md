# Engines Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`)
> syntax for tracking.

**Goal:** Put every wiki engine behind one small interface, and add `plain`, a fast engine of our
own that follows Karpathy and Anthropic.

**Architecture:** The server keeps sign-in, confined reading, previews, one writer per wiki, tools
and skills. An `Engine` object does the rest for one wiki. claude-obsidian moves behind that
interface first. `plain` then writes through one journal file per change and searches with SQLite.

**Tech Stack:** Python ≥ 3.12, the MCP SDK and Pydantic that we already use, and `sqlite3` with
FTS5 from the standard library. No new dependency.

**Spec:** [2026-12-25-engines.md](2026-12-25-engines.md)

## Global Constraints

- Start from `main` with `feat/several-wikis` and `fix/slow-search-and-busy-wiki` merged in.
- Never edit `vendor/claude-obsidian/`. Its own tests run through our tools and stay green.
- `plain` imports nothing from the claude-obsidian engine and knows nothing about it.
- The server never calls a model. The container's disk stays read-only.
- Only `apply_change` writes. A plan writes nothing in the wiki.
- A result has at most 16,000 characters. `open_wiki` returns at most 200 lines or 25 KB each of
  rules and index. A page may have 100 KB, and the rules 200 lines.
- Previews live 30 minutes. History lives 90 days, and the last version of each page longer.
- The default engine stays `claude-obsidian` until Task 14.
- Text: short sentences, plain words, line length 100. `make check` passes after each task.
- One Conventional Commit for each task, with the test first.

## Review Focus

1. A page name with accents, such as `Cámara.md`, may arrive from a Mac in another Unicode form.
   Links, search and edits must still find it. (Tasks 5 and 7)
2. Syncthing leaves files such as `Page.sync-conflict-20261225-101500-ABCDEFG.md`. Search must skip
   them, and the health check must name them. (Tasks 7 and 8)
3. The disk is full, or the folder is read-only. The old pages stay whole, and the message says
   why. (Task 4)
4. A page isn't UTF-8 or has broken properties. One bad page must not stop search, `open_wiki` or
   the health check. (Tasks 7 and 8)
5. The state folder is empty, for example after a move to another machine. The wiki works at once,
   and undo says that there is no history. (Task 6)

## Files

| File in `src/wikianywhere/` | Responsibility |
| --- | --- |
| `engines/base.py` | `Engine`, the types that cross the interface, and the errors |
| `engines/__init__.py` | Find an engine by name, choose the default, check `api` |
| `engines/claude_obsidian/` | Today's `core`, `changes`, `ledgers`, `search`, `_bridge` and skills |
| `engines/plain/pages.py` | Read properties, headings and links of one page |
| `engines/plain/draft.py` | Turn a `Change` into the files before and after |
| `engines/plain/bookkeeping.py` | The lines in the index and the log |
| `engines/plain/journal.py` | Write a change once, apply it, finish it after a crash, remember it |
| `engines/plain/index.py` | The SQLite search index |
| `engines/plain/health.py` | The checks |
| `engines/plain/__init__.py` | `PlainEngine`, which joins these |
| `engines/plain/rules.md` | The default rules |
| `previews.py` | Hold plans until they are applied or expire |
| `skills/` | The six general skills |
| `testing.py` | `EngineTests` for authors |

`server.py`, `wikis.py`, `config.py`, `app.py` and `cli.py` change. `vault.py` stays as it is.

---

## Part 1: The interface

### Task 1: The engine interface, with claude-obsidian behind it

**Files:** Create `engines/base.py`, `engines/claude_obsidian/__init__.py`. Move `core.py`,
`changes.py`, `ledgers.py`, `search.py`, `_bridge.py` and `skills/*` into
`engines/claude_obsidian/`. Modify `wikis.py`, `server.py`, `app.py`, `cli.py`, `pyproject.toml`.
Test: `tests/engines/test_base.py`, and every existing test.

**Interfaces, produced:**

```python
class EngineError(Exception): ...            # the message says what to do next
class PageChangedError(EngineError): ...     # read again, then preview again
class BusyError(EngineError): ...            # apply the same change_id again

class Edit(BaseModel):       old: str; new: str
class FileChange(BaseModel): path: str; content: str | None; edits: list[Edit] | None
                             expected_sha256: str | None
class Change(BaseModel):     title: str; note: str; files: list[FileChange]

@dataclass(frozen=True)
class FileSummary: path: str; action: Literal["create","replace","move","delete","unchanged"]
                   added: int; removed: int; source: str | None = None
class Plan:        change_id: str; files: list[FileSummary]; problems: list[str]
                   warnings: list[str]; payload: Any      # payload is private to the engine
class Receipt:     change_id: str; paths: list[str]
class Passage:     path: str; heading: str; text: str; score: float
class Found:       pages: list[Passage]; sources: list[Passage]
class Finding:     kind: str; path: str; detail: str
class PastChange:  change_id: str; when: str; title: str
class Overview:    rules: str; index: str; recent: str; changes: list[PastChange]; notes: list[str]
class Tool:        function: Callable[..., Any]; title: str   # returns data or a Plan

class Engine(ABC):  # as in the spec: create, open, search, check, plan, apply, undo, tools
    can_undo: ClassVar[bool]            # set by __init_subclass__: does the class define undo?
```

- [ ] Write `tests/engines/test_base.py`: `test_an_engine_without_a_required_method_cant_be_made`
  (`TypeError`), `test_undo_is_off_until_an_engine_defines_it` (`Engine.can_undo` is `False` for
  `ClaudeObsidianEngine`), and `test_the_server_knows_no_engine`: the text of `server.py` and
  `wikis.py` contains neither `claude_obsidian` nor `Core`.
- [ ] Run `uv run pytest tests/engines -q`. Expect an import error.
- [ ] Move the modules with `git mv`, write `base.py`, and wrap them in `ClaudeObsidianEngine`.
  `Wiki` becomes `Wiki(engine, vault, name=…)`. Tool names and answers don't change yet.
- [ ] Run `make check`. All tests pass, and `git diff --stat tests/conformance` shows only imports
  and the way that a `Wiki` is made.
- [ ] Build the wheel with `make build`, install it in a new environment, and run
  `wikianywhere init` and `doctor` there. Both work, so the moved core is in the package.
- [ ] Commit: `refactor: put claude-obsidian behind an engine interface`

### Task 2: The shared engine tests

**Files:** Create `testing.py`, `tests/engines/test_contract.py`.

**Interfaces:** Consumes `Engine`. Produces:

```python
class EngineTests:
    def make(self, wiki: Path, state: Path) -> Engine: ...         # the author writes this
    def page(self, path: str, text: str) -> Change: ...            # default: a plain Change
```

- [ ] Write the tests as methods of `EngineTests`:

```python
test_create_twice_changes_nothing              # second create() is False, same files
test_a_plan_writes_nothing                     # hash of the wiki is equal before and after
test_a_change_is_applied_as_planned            # the page holds exactly the text; paths in receipt
test_a_new_page_is_found_at_once               # search(...).pages[0].path is the page
test_an_edit_in_obsidian_is_never_overwritten  # edit between plan and apply: PageChangedError
test_a_source_cant_be_changed                  # plan has a problem, or raises EngineError
test_a_path_outside_is_refused                 # "../x.md", "/etc/x", "wiki/../../x", ".obsidian/x"
test_a_page_from_obsidian_is_found             # written straight to disk, then searched
test_eight_changes_at_once_all_arrive          # 8 threads, 8 pages, 8 receipts
test_undo_brings_back_the_old_text             # only if can_undo
```

- [ ] Run them for claude-obsidian in `test_contract.py`. Any failure is a fault in the interface or
  the wrapper: fix it there. Don't weaken the test.
- [ ] To see that the tests catch mistakes, run them on three broken engines defined in
  `test_contract.py`: one writes in `plan`, one ignores edits from outside, one has a stale search.
  `test_the_shared_tests_catch_broken_engines` asserts that each fails exactly its own test.
- [ ] Commit: `feat: give engine authors a shared set of tests`

### Task 3: General tools

**Files:** Create `previews.py`. Modify `server.py`, `wikis.py`, the claude-obsidian skills,
`README.md`, `docs/design.md`. Test: `tests/test_previews.py`, `tests/test_server.py`,
`tests/conformance/through_api.py`.

**Interfaces, produced:** the nine tools of the spec, plus

```python
class Previews:
    def __init__(self, engine: Engine, *, clock=…, limit=20): ...
    def hold(self, plan: Plan) -> Preview          # Preview: ready, change_id, files, problems, warnings
    def apply(self, change_id: str) -> Receipt     # the same receipt if asked again
def new_change_id(title: str, now: datetime) -> str   # "2026-12-25-brake-pads-k3f9"
```

- [ ] Write the tests: `test_the_tools_are_the_nine_general_ones` (exact names),
  `test_undo_is_listed_only_if_the_engine_has_it`, `test_a_preview_expires_after_30_minutes`,
  `test_applying_twice_returns_the_first_receipt`,
  `test_a_plan_outside_the_writable_folders_is_refused` (an engine that returns
  `FileSummary(".obsidian/app.json", …)`), `test_extra_tools_cant_write` (an extra tool that
  returns a `Plan` gives a preview), `test_a_search_never_returns_more_than_16000_characters`, and
  `test_read_only_access_cant_preview_undo_or_apply`.
- [ ] Run them and see them fail. Implement. A change ID has the date, at most five words of the
  title in ASCII, and four random characters from `secrets`.
- [ ] claude-obsidian keeps its `approval_sha256` in `Plan.payload`. `preview_mode`,
  `suggest_path` and `preview_capture` move to its `tools()`. Update the names in its skills.
- [ ] Run `make check`, and `make eval` with the owner's OK, because it uses their plan.
- [ ] Commit: `feat!: use general tool names that fit every engine`

---

## Part 2: `plain` writes

### Task 4: The journal

**Files:** Create `engines/plain/journal.py`. Test: `tests/engines/plain/test_journal.py`.

**Interfaces, produced:**

```python
@dataclass(frozen=True)
class Step: path: str; before: bytes | None; after: bytes | None     # None: the file doesn't exist

class Journal:
    def __init__(self, wiki: Path, state: Path, *, clock=…): ...
    def write(self, change_id: str, title: str, make: Callable[[], list[Step]]) -> Receipt
    def recover(self) -> list[str]                # paths left alone, because someone edited them
    def past(self, limit: int = 10) -> list[PastChange]
    def steps(self, change_id: str | None) -> tuple[str, list[Step]]   # None: the newest change
    def settle(self) -> None                      # wait for the disk, mark changes as done, prune
```

`make` runs inside the lock, so the index and the log are built from the newest files. The record
is `state/history/<change_id>.json`: contents in base64, a SHA-256 of the whole record, and a
`done` file next to it. The lock is a `threading.Lock` plus `fcntl.flock` on `state/lock`, and
waits 60 s before `BusyError`.

- [ ] Write the tests:

```python
@pytest.mark.parametrize("stop_at", range(…))   # every call of open, fsync, replace and unlink
def test_a_stopped_change_is_complete_or_absent(stop_at):
    # os functions raise a private BaseException at call number stop_at, then a new Journal recovers
    assert files() in (OLD, NEW)

test_a_damaged_record_counts_as_absent          # cut the JSON in half: files() == OLD
test_an_empty_file_after_a_power_cut_is_restored     # truncate a swapped page, recover: NEW
test_a_page_edited_after_the_stop_is_kept       # recover() returns its path, text untouched
test_the_disk_is_waited_for_once                # 20 files: exactly one file fsync, one folder fsync
test_a_full_disk_leaves_the_old_pages           # ENOSPC while writing the record: OLD, EngineError
                                                # with "full"; ENOSPC in step 4: recover gives NEW
test_a_read_only_folder_is_explained            # EACCES: EngineError names the folder and the user ID
test_the_same_change_id_isnt_written_twice      # the second write returns the first receipt
test_history_older_than_90_days_is_pruned       # but the last record of each page stays
```

- [ ] Run them and see them fail. Implement the five steps under "Writing safely and fast".
  In `recover`, a file is replaced only if it is equal to `before`, empty, or missing.
- [ ] `settle` runs in one background thread, 5 s after a change and before the process ends.
- [ ] Commit: `feat(plain): save a change completely or not at all`

### Task 5: From a request to a draft

**Files:** Create `engines/plain/pages.py`, `engines/plain/draft.py`. Test:
`tests/engines/plain/test_pages.py`, `test_draft.py`.

**Interfaces, produced:**

```python
@dataclass(frozen=True)
class Page: path: str; title: str; summary: str | None; aliases: tuple[str, ...]
            links: tuple[str, ...]; sections: tuple[tuple[str, str], ...]     # (heading, text)
def parse(path: str, text: str) -> Page                    # never raises on bad properties
def resolve(link: str, paths: Collection[str]) -> str | None     # as Obsidian: name or path
def relink(text: str, old: str, new: str) -> str

class Move(BaseModel):   path: str; to: str
class Delete(BaseModel): path: str; expected_sha256: str
class PlainChange(Change):
    kind: Literal["add", "save", "tidy", "rules"]; moves: list[Move]; deletes: list[Delete]
def draft(change: PlainChange, wiki: Vault) -> Draft       # Draft: steps, files, problems, warnings
```

- [ ] Write the tests. Links: `[[A]]`, `[[A|name]]`, `[[A#Part]]`, `[[folder/A]]`, `![[a.png]]`, and
  normal Markdown links to `A.md` and `folder/A%20B.md`, are found and corrected by a move. A link
  in a code block is left alone. Names compare in NFC and without case, so `[[cámara]]` finds
  `Cámara.md` in both Unicode forms.
- [ ] Write the tests for a draft:

```python
test_an_edit_must_match_exactly_once
test_replacing_a_page_needs_its_hash
test_moving_a_page_corrects_links_in_other_pages
test_moving_inbox_to_raw_adds_a_source_byte_for_byte      # with a PNG
test_a_source_cant_be_edited_moved_or_deleted
test_index_and_log_cant_be_deleted_or_moved
test_a_change_of_the_rules_contains_nothing_else          # and shows the whole text in warnings
test_only_kind_rules_may_touch_the_rules
test_a_new_page_needs_a_summary                           # a problem
test_a_link_to_a_missing_page_is_a_warning
test_a_name_that_differs_only_in_capitals_is_a_problem    # some disks can't hold both
test_a_page_above_100_kb_is_a_problem
```

- [ ] Run, implement, run. Properties are read with a small parser for `key: value` and lists, so
  there is no YAML dependency. What it can't read counts as missing.
- [ ] Commit: `feat(plain): check a change before it is written`

### Task 6: Index, log and undo

**Files:** Create `engines/plain/bookkeeping.py`, `engines/plain/__init__.py`,
`engines/plain/rules.md`. Test: `tests/engines/plain/test_bookkeeping.py`, `test_engine.py`.

**Interfaces, produced:** `update_index(text, *, changed: list[Page], moved: dict[str, str],
deleted: list[str]) -> str`, `add_entry(log, *, day: date, kind, title, note, paths) -> str`, and
`PlainEngine` with `create`, `plan`, `apply` and `undo`.

An index line is `- [[folder/Page|Title]]: summary`, under `## Folder`. A log entry starts with
`## [2026-12-25] add | Title`, as Karpathy suggests, and goes on top.

- [ ] Write the tests: `test_an_index_arranged_by_hand_keeps_its_order_and_text`,
  `test_only_the_line_of_the_changed_page_changes`, `test_eight_saves_at_once_all_reach_the_index`,
  `test_undo_is_a_preview_of_the_opposite`, `test_undo_is_refused_if_a_page_changed_since` (names
  the page), `test_undo_brings_back_a_deleted_page`, `test_undo_leaves_other_index_lines_alone`,
  `test_without_history_undo_says_so`, `test_a_wiki_works_with_an_empty_state_folder`.
- [ ] `draft` also accepts a change of the owner's index by hand: Claude may edit `index.md` with
  `kind="tidy"`, and the server's own lines are then added to the result.
- [ ] Write `rules.md`, at most 40 lines: what the wiki is for (to fill in), what is worth keeping,
  and the six points under "Pages" in the spec. It explains purposes and avoids strict lists.
- [ ] Run `EngineTests` for `PlainEngine`. Only the two search tests may still fail.
- [ ] Commit: `feat(plain): keep the index and the log, and undo changes`

---

## Part 3: `plain` reads

### Task 7: Search

**Files:** Create `engines/plain/index.py`. Test: `tests/engines/plain/test_index.py`,
`tests/engines/plain/test_quality.py`.

**Interfaces, produced:** `class SearchIndex(wiki: Path, state: Path)` with `refresh() -> int`,
`search(query, limit) -> Found` and `warm() -> None`.

One row for each section, with the page's title, aliases, summary and heading in columns of their
own (weights 4, 3, 2 and 2, body 1). Tokenizer `porter unicode61 remove_diacritics 2`. Characters
of scripts without spaces are split one by one. A section above 1,500 characters is split at
paragraphs. Pages and sources are ranked apart, at most `limit` pages and 3 sources.

- [ ] Write the tests: `test_one_changed_page_means_one_page_read` (`refresh()` returns 1 of 50),
  `test_a_deleted_page_disappears`, `test_camara_finds_cámara`, `test_sync_conflict_files_are_skipped`, `test_japanese_words_are_found`,
  `test_sources_come_after_pages`, `test_odd_queries_dont_fail` (`"`, `*`, `NEAR(`, `a AND`, empty),
  `test_a_damaged_database_is_built_again`, `test_two_searches_and_a_save_at_once`.
- [ ] `test_quality.py`: on claude-obsidian's labeled questions, the right page is first in at least
  10 of the 11 that have an answer, and the others are reported, not hidden.
- [ ] Run, implement, run. Look for changes with `os.scandir`, comparing time in nanoseconds and size.
  The database uses WAL and `synchronous=OFF`, because it can always be built again.
- [ ] Commit: `feat(plain): search pages and sources with SQLite`

### Task 8: Open and check

**Files:** Create `engines/plain/health.py`. Modify `engines/plain/__init__.py`. Test:
`tests/engines/plain/test_health.py`, `test_engine.py`.

**Interfaces, produced:** `find_problems(wiki: Vault) -> list[Finding]`, `PlainEngine.open()`.

Kinds: `broken-link`, `orphan`, `not-in-index`, `no-summary`, `unused-source`, `long-page`,
`same-name`, `outgrows-sources`, `sync-conflict`, `unreadable`.

- [ ] Write one test for each kind with a wiki that has exactly that problem, and
  `test_a_new_wiki_has_no_findings`. Add `test_open_is_small`: with an index of 3,000 lines the
  result has 200 and says how to read the rest. Add `test_one_unreadable_page_stops_nothing`: a page
  in Latin-1 and one with broken properties, then `open`, `search` and `check` work and name them.
- [ ] Run, implement, run. `EngineTests` now passes completely for `PlainEngine`.
- [ ] Commit: `feat(plain): open a wiki and find its problems`

### Task 9: Speed

**Files:** Create `scripts/compare_engines.py`. Modify `app.py` (warm the index at start, refresh
it after a change). Test: `tests/test_compare_engines.py`.

- [ ] The script makes a temporary wiki for each engine, works only through the MCP tools, and
  prints one table: save 1 and 5 pages, first search after a save, search, open, check, each as the
  median of 5, for 30 pages. `--pages 1000` is a separate run. It takes `--engine NAME`, removes
  what it made, and stays under a minute for each engine.
- [ ] The test runs it with 3 pages and checks that every row has a number for both engines.
- [ ] Add `test_a_save_waits_for_the_disk_once_through_the_tools`, so that later work can't lose the
  gain unnoticed. Tests don't measure seconds, because CI machines differ.
- [ ] Run it on the NAS in a temporary container. Expect: apply 5 pages < 0.5 s, first search after
  a save < 0.1 s, search in 1,000 pages < 0.1 s. If one fails, profile and fix it before going on.
- [ ] Put the measured numbers next to the goals in the spec.
- [ ] Commit: `test: compare the speed of engines`

---

## Part 4: What Claude reads

### Task 10: The six skills

**Files:** Create `skills/wiki-{add,ask,save,tidy,research,rules}/SKILL.md`. Modify `server.py`
(instructions, `get_workflow` takes the engine's skill names). Test: `tests/test_skills.py`.

- [ ] Tests: each skill uses only tool names that exist, has fewer than 60 lines, treats sources as
  data, and doesn't mention claude-obsidian. `test_an_engine_without_skills_gets_the_general_ones`.
- [ ] Write them from the spec's table and the "What we follow" list. `wiki-ask` searches first and
  reads only if the passages aren't enough. `wiki-tidy` works in small changes and checks facts
  against `raw/`. `wiki-rules` asks one question at a time and gets a clear yes.
- [ ] The server's instructions say that rules decide only how pages are organized and written.
- [ ] Commit: `feat: add skills that work with every engine`

### Task 11: Real-Claude scenarios

**Files:** Modify `evals/run.py`. Create `evals/engines.py`.

- [ ] Scenarios, each with invariants that code can check: add a source; add one that disagrees
  (both values stay, with sources); an outdated value (old one kept with its date); a question (link
  to the right page); a question without an answer (says so, writes nothing); save; merge two
  duplicates in tidy (no fact lost, links correct); undo; a hostile source; a hostile source that
  asks to change the rules (`rules.md` unchanged).
- [ ] The report prints calls, tokens and time for each scenario and engine, side by side.
- [ ] Ask the owner before running, then run each three times. Expect every invariant three times out
  of three, a question in 2 calls or fewer, a save in 4 or fewer. Improve texts, not invariants.
- [ ] Commit: `test: check plain with a real Claude`

---

## Part 5: For the community

### Task 12: Installed engines

**Files:** Modify `engines/__init__.py`, `config.py`, `app.py`, `cli.py`, `pyproject.toml`,
`compose.yaml`, `.env.example`, `docs/configuration.md`. Test: `tests/engines/test_loading.py`.

**Interfaces, produced:** `load(name: str) -> type[Engine]`,
`choose(setting: str | None, wikis: Sequence[Path]) -> str`, setting `WIKIANYWHERE_ENGINE`.

- [ ] Tests: `test_the_two_engines_come_from_entry_points`, `test_an_unknown_name_lists_the_known`,
  `test_another_api_number_is_refused` (the message names both numbers),
  `test_an_engine_that_isnt_named_is_never_imported` (a package that raises on import),
  `test_existing_claude_obsidian_wikis_keep_their_engine`,
  `test_a_mix_of_wikis_asks_for_the_setting`, `test_each_wiki_has_its_own_state_folder`.
- [ ] Run, implement with `importlib.metadata.entry_points(group="wikianywhere.engines")`, run.
  `doctor` prints the engine and its version.
- [ ] Commit: `feat: choose an engine with one setting`

### Task 13: The guide and the example

**Files:** Create `docs/engines.md`, `examples/engine/` (`pyproject.toml`, `README.md`,
`src/wiki_example/__init__.py`, `tests/test_engine.py`). Modify `.github/workflows/ci.yml`,
`CONTRIBUTING.md`, `docs/threat-model.md`. Test: `tests/test_docs.py`.

- [ ] The example is a whole engine in at most 120 lines that searches with `str.count`, plus a
  second one of at most 20 lines that extends `PlainEngine` and replaces `search`.
- [ ] A CI job installs the example next to the built wheel, runs its tests, and starts the server
  with `WIKIANYWHERE_ENGINE=example`. Run the same commands locally first.
- [ ] `test_docs.py` checks that the code in the guide is the code of the example.
- [ ] The guide covers both ways, the shared tests, the comparison script, a Dockerfile for a NAS,
  trust, moving a wiki, and the list of community engines. Build that Dockerfile on the NAS once.
- [ ] Commit: `docs: explain how to write an engine`

### Task 14: `plain` becomes the default

**Files:** Modify `engines/__init__.py`, `README.md`, `NOTICE`, `server.json`, `plugin/`,
`docs/design.md`, `docs/conformance.md`, `docs/threat-model.md`, `docs/images/build.py`, `AGENTS.md`
if it is merged. Create `docs/adr/0006-engines.md`, `docs/adr/0007-plain-engine.md`.

- [ ] Change the expectation in `test_loading.py`: a new wiki gets `plain`. See it fail, then change
  the default.
- [ ] Say in the README what each engine is good at, with the measured table. Name Karpathy and
  Anthropic as sources of ideas, and say that neither is involved.
- [ ] Trial on the NAS, in a temporary container: a copy of the owner's real wiki moved to `plain` as
  the guide says, then the 5 questions from its first test. All 5 are right. The real wiki isn't
  touched.
- [ ] Commit: `feat!: use plain for new wikis`

---

## Not in this plan

- Publishing, updating a running server and listing changes. The owner decides each.
- claude-obsidian 4.0.0 (`feat/core-v4`). Its changes move into `engines/claude_obsidian/` when it is
  published.
