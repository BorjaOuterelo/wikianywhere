"""Search finds what is there now, and survives whatever is in the files."""

import os
import sqlite3
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from wikianywhere.engines.base import EngineError
from wikianywhere.engines.plain.index import SearchIndex


@pytest.fixture
def wiki(tmp_path: Path) -> Path:
    for folder in ("wiki", "raw"):
        (tmp_path / "vault" / folder).mkdir(parents=True)
    return tmp_path / "vault"


@pytest.fixture
def index(wiki: Path, tmp_path: Path) -> SearchIndex:
    return SearchIndex(wiki, tmp_path / "state")


def put(wiki: Path, path: str, text: str | bytes) -> None:
    (wiki / path).parent.mkdir(parents=True, exist_ok=True)
    (wiki / path).write_bytes(text.encode() if isinstance(text, str) else text)


def found(index: SearchIndex, query: str) -> list[str]:
    return [passage.path for passage in index.search(query, 5).pages]


def test_the_best_passage_comes_first_with_its_heading(wiki: Path, index: SearchIndex) -> None:
    put(wiki, "wiki/Tea.md", "# Tea\n\nA drink.\n\n## Gyokuro\n\nShaded before harvest.\n")
    put(wiki, "wiki/Coffee.md", "# Coffee\n\nHarvest is in winter.\n")

    best = index.search("shaded harvest", 5).pages[0]

    assert (best.path, best.heading) == ("wiki/Tea.md", "Tea > Gyokuro")
    assert best.text == "Shaded before harvest."


def test_a_title_counts_more_than_a_mention(wiki: Path, index: SearchIndex) -> None:
    put(wiki, "wiki/Notes.md", "Pads here, and pads there, near the wall and the door.\n")
    put(wiki, "wiki/Pads.md", "They wear out.\n")
    put(wiki, "wiki/Brakes.md", "---\naliases: [stoppers]\n---\n\nThey stop.\n")

    assert found(index, "pads")[0] == "wiki/Pads.md"
    assert found(index, "stoppers") == ["wiki/Brakes.md"]


def test_one_changed_page_means_one_page_read(wiki: Path, index: SearchIndex) -> None:
    for number in range(50):
        put(wiki, f"wiki/{number}.md", f"Page {number}.\n")

    assert index.refresh() == 50
    assert index.refresh() == 0
    put(wiki, "wiki/7.md", "Something else.\n")
    assert index.refresh() == 1
    assert found(index, "something") == ["wiki/7.md"]


def test_the_index_outlives_the_server(wiki: Path, tmp_path: Path, index: SearchIndex) -> None:
    put(wiki, "wiki/A.md", "Text.\n")
    index.refresh()

    assert SearchIndex(wiki, tmp_path / "state").refresh() == 0


def test_a_deleted_page_disappears(wiki: Path, index: SearchIndex) -> None:
    put(wiki, "wiki/Tea.md", "A drink.\n")
    assert found(index, "drink")
    (wiki / "wiki/Tea.md").unlink()

    assert found(index, "drink") == []
    assert index.pages() == {}


@pytest.mark.parametrize("form", ["NFC", "NFD"])
def test_a_word_without_accents_finds_one_with_them(
    wiki: Path, index: SearchIndex, form: str
) -> None:
    path = unicodedata.normalize(form, "wiki/Cámara.md")  # type: ignore[arg-type]
    put(wiki, path, "Una óptica nueva.\n")

    assert found(index, "camara") == found(index, "Cámara") == found(index, "optica") == [path]


def test_japanese_words_are_found(wiki: Path, index: SearchIndex) -> None:
    put(wiki, "wiki/A.md", "日本語の全文検索を試す。\n")
    put(wiki, "wiki/B.md", "文章の検査。\n")

    assert found(index, "全文検索")[0] == "wiki/A.md"
    assert index.search("全文検索", 5).pages[0].text == "日本語の全文検索を試す。"
    assert found(index, "全文検索の方法")[0] == "wiki/A.md"


def test_sources_come_after_pages(wiki: Path, index: SearchIndex) -> None:
    put(wiki, "wiki/Tea.md", "A drink.\n")
    put(wiki, "raw/tea.txt", "Tea is a drink. " * 5)
    put(wiki, "raw/tea photo.png", b"\x89PNG\x00")

    result = index.search("tea drink", 5)

    assert [passage.path for passage in result.pages] == ["wiki/Tea.md"]
    assert {passage.path for passage in result.sources} == {"raw/tea.txt", "raw/tea photo.png"}


def test_rules_index_and_log_are_not_answers(wiki: Path, index: SearchIndex) -> None:
    for name in ("rules", "index", "log"):
        put(wiki, f"wiki/{name}.md", "Tea.\n")
    put(wiki, "wiki/tea/index.md", "Tea.\n")

    assert found(index, "tea") == ["wiki/tea/index.md"]
    assert "wiki/index.md" in index.pages()


def test_a_long_page_doesnt_fill_the_results(wiki: Path, index: SearchIndex) -> None:
    put(wiki, "wiki/Long.md", "".join(f"## Tea {n}\n\nTea, tea and tea.\n\n" for n in range(9)))
    put(wiki, "wiki/Short.md", "Some tea, and other things that people drink in the morning.\n")

    assert "wiki/Short.md" in found(index, "tea")


def test_long_sections_are_split_at_paragraphs(wiki: Path, index: SearchIndex) -> None:
    paragraphs = [f"Paragraph {n} is about word{n}. " + "x " * 300 for n in range(6)]
    put(wiki, "wiki/Long.md", "# Long\n\n" + "\n\n".join(paragraphs))
    put(wiki, "wiki/Wall.md", "wall " * 2000)

    [best] = index.search("word4", 1).pages

    assert best.text.startswith("Paragraph 4") or "\n\nParagraph 4" in best.text
    assert len(best.text) <= 1500
    assert all(len(passage.text) <= 1500 for passage in index.search("wall", 5).pages)


@pytest.mark.parametrize(
    "query", ['"', "*", "NEAR(", "a AND", "", "  ", "()", "x" * 1000, "tea:", "-tea", "^", "\0"]
)
def test_odd_queries_dont_fail(wiki: Path, index: SearchIndex, query: str) -> None:
    put(wiki, "wiki/Tea.md", "A drink.\n")

    index.search(query, 5)


def test_sync_conflict_files_are_skipped(wiki: Path, index: SearchIndex) -> None:
    put(wiki, "wiki/Tea.sync-conflict-20261225-101500-ABCDEFG.md", "A drink.\n")
    put(wiki, "wiki/.hidden.md", "A drink.\n")
    put(wiki, "wiki/.trash/Tea.md", "A drink.\n")

    assert found(index, "drink") == []
    assert index.conflicts() == ["wiki/Tea.sync-conflict-20261225-101500-ABCDEFG.md"]


def test_links_out_of_the_wiki_are_not_followed(
    wiki: Path, index: SearchIndex, tmp_path: Path
) -> None:
    put(tmp_path, "outside/Secret.md", "A drink.\n")
    (wiki / "wiki/linked").symlink_to(tmp_path / "outside")
    (wiki / "wiki/Linked.md").symlink_to(tmp_path / "outside/Secret.md")

    assert found(index, "drink") == []


def test_one_bad_page_stops_nothing(wiki: Path, index: SearchIndex) -> None:
    put(wiki, "wiki/Latin.md", "año".encode("latin-1"))
    put(wiki, "wiki/Broken.md", "---\naliases: [\nsummary\n---\n\nA drink.\n")
    put(wiki, "wiki/Good.md", "A drink.\n")

    assert set(found(index, "drink")) == {"wiki/Broken.md", "wiki/Good.md"}
    assert index.unreadable() == ["wiki/Latin.md"]
    assert found(index, "latin") == ["wiki/Latin.md"]


@pytest.mark.parametrize("damage", [b"not a database at all" * 100, b""])
def test_a_damaged_database_is_built_again(wiki: Path, tmp_path: Path, damage: bytes) -> None:
    put(wiki, "wiki/Tea.md", "A drink.\n")
    SearchIndex(wiki, tmp_path / "state").close()
    first = SearchIndex(wiki, tmp_path / "state")
    first.refresh()
    first.close()
    [database] = (tmp_path / "state").glob("*.sqlite3")
    database.write_bytes(damage)

    assert found(SearchIndex(wiki, tmp_path / "state"), "drink") == ["wiki/Tea.md"]


def test_an_older_format_is_built_again(wiki: Path, tmp_path: Path) -> None:
    put(wiki, "wiki/Tea.md", "A drink.\n")
    first = SearchIndex(wiki, tmp_path / "state")
    first.refresh()
    first.close()
    [database] = (tmp_path / "state").glob("*.sqlite3")
    with sqlite3.connect(database) as connection:
        connection.execute("PRAGMA user_version = 999")
    connection.close()

    assert found(SearchIndex(wiki, tmp_path / "state"), "drink") == ["wiki/Tea.md"]


def test_a_state_folder_that_cant_be_written_is_explained(wiki: Path, tmp_path: Path) -> None:
    (tmp_path / "state").mkdir(mode=0o500)

    with pytest.raises(EngineError, match="state folder"):
        SearchIndex(wiki, tmp_path / "state").search("tea", 5)


def test_two_searches_and_a_save_at_once(wiki: Path, index: SearchIndex) -> None:
    for number in range(30):
        put(wiki, f"wiki/{number}.md", "A drink.\n")

    def work(number: int) -> int:
        put(wiki, f"wiki/new {number}.md", "A drink.\n")
        return len(index.search("drink", 20).pages)

    with ThreadPoolExecutor(8) as pool:
        assert set(pool.map(work, range(24))) == {20}
    assert len(index.pages()) == 54


def test_several_processes_can_start_with_a_new_wiki(wiki: Path, tmp_path: Path) -> None:
    """The server and `wikianywhere doctor` may both create the index at the same moment."""
    put(wiki, "wiki/Tea.md", "A drink.\n")
    for number in range(30):
        indexes = [SearchIndex(wiki, tmp_path / f"state {number}") for _ in range(4)]
        together = Barrier(len(indexes))

        def first_search(index: SearchIndex, together: Barrier = together) -> list[str]:
            together.wait()
            return found(index, "drink")

        with ThreadPoolExecutor(len(indexes)) as pool:
            assert list(pool.map(first_search, indexes)) == [["wiki/Tea.md"]] * len(indexes)
        for index in indexes:
            index.close()


def test_several_processes_can_read_the_same_new_pages(wiki: Path, tmp_path: Path) -> None:
    for number in range(150):
        put(wiki, f"wiki/{number}.md", "A drink.\n" * 20)
    indexes = [SearchIndex(wiki, tmp_path / "state") for _ in range(4)]
    together = Barrier(len(indexes))

    def count(index: SearchIndex) -> int:
        together.wait()
        return len(index.pages())

    with ThreadPoolExecutor(len(indexes)) as pool:
        assert list(pool.map(count, indexes)) == [150] * len(indexes)
    for index in indexes:
        index.close()


def test_pages_are_described_without_reading_them_again(wiki: Path, index: SearchIndex) -> None:
    put(wiki, "wiki/Tea.md", "---\nsummary: A drink\naliases: [cha]\n---\n\n[[Cup]]\n")

    page = index.pages()["wiki/Tea.md"]

    assert (page.title, page.summary, page.aliases, page.links) == (
        "Tea",
        "A drink",
        ("cha",),
        ("Cup",),
    )
    assert page.size == (wiki / "wiki/Tea.md").stat().st_size
    assert index.files() == {"wiki/Tea.md": page.size}


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS refuses names that aren't UTF-8")
def test_a_name_that_isnt_utf8_is_skipped_and_reported(wiki: Path, index: SearchIndex) -> None:
    put(wiki, "wiki/Tea.md", "Green tea.")
    (wiki / "raw" / os.fsdecode(b"a\xf1o.pdf")).write_bytes(b"old zip")

    assert found(index, "tea") == ["wiki/Tea.md"]
    assert index.skipped() == {"raw/a\ufffdo.pdf": "its name is not UTF-8: rename it"}


@pytest.mark.skipif(os.geteuid() == 0, reason="root may open everything")
@pytest.mark.parametrize("mode", [0o000, 0o400])
def test_a_folder_that_cant_be_opened_is_skipped_and_reported(
    wiki: Path, index: SearchIndex, mode: int
) -> None:
    put(wiki, "wiki/Tea.md", "Green tea.")
    put(wiki, "raw/private/a.md", "Secret tea.")
    (wiki / "raw/private").chmod(mode)
    try:
        assert found(index, "tea") == ["wiki/Tea.md"]
        assert index.skipped() == {"raw/private": "the server may not open this folder"}
    finally:
        (wiki / "raw/private").chmod(0o700)


@pytest.mark.skipif(os.geteuid() == 0, reason="root may open everything")
def test_pages_that_cant_be_opened_at_all_are_an_error(wiki: Path, index: SearchIndex) -> None:
    (wiki / "wiki").chmod(0o000)
    try:
        with pytest.raises(EngineError, match="the server may not open the folder wiki"):
            index.search("tea", 5)
    finally:
        (wiki / "wiki").chmod(0o700)


def test_folders_of_the_nas_itself_dont_count(wiki: Path, index: SearchIndex) -> None:
    put(wiki, "raw/@eaDir/photo.jpg/SYNO", "tea")
    put(wiki, "raw/#recycle/old.md", "tea")

    assert index.files() == {}
    assert index.skipped() == {}
