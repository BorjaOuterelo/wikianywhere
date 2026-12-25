import hashlib
import os
import sys
import unicodedata
from pathlib import Path

import pytest

from wikianywhere.vault import Vault, VaultPathError


@pytest.fixture
def reader(vault: Path) -> Vault:
    return Vault(vault)


def test_read_returns_text_and_hash(reader: Vault, vault: Path) -> None:
    (vault / "wiki/Té.md").write_text("Té verde\n", encoding="utf-8")

    note = reader.read("wiki/Té.md")

    assert note.text == "Té verde\n"
    assert note.sha256 == hashlib.sha256("Té verde\n".encode()).hexdigest()


@pytest.mark.parametrize(
    "path",
    [
        "../outside.md",
        "wiki/../../outside.md",
        "/etc/passwd",
        "wiki//index.md",
        "wiki\\index.md",
        "wiki/a\0b.md",
        "",
        "wiki/.hidden.md",
        ".claude-obsidian.json",
        ".vault-meta/transactions",
        ".obsidian/app.json",
        "private/diary.md",
        "wikia/index.md",
    ],
)
def test_paths_outside_the_readable_folders_are_refused(reader: Vault, path: str) -> None:
    with pytest.raises(VaultPathError):
        reader.read(path)


def test_symlinked_files_are_refused(reader: Vault, vault: Path, tmp_path: Path) -> None:
    (tmp_path / "secret.txt").write_text("secret")
    (vault / "wiki/link.md").symlink_to(tmp_path / "secret.txt")

    with pytest.raises(VaultPathError):
        reader.read("wiki/link.md")


def test_symlinked_folders_are_refused(reader: Vault, vault: Path, tmp_path: Path) -> None:
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside/secret.md").write_text("secret")
    (vault / "wiki/linked").symlink_to(tmp_path / "outside")

    with pytest.raises(VaultPathError):
        reader.read("wiki/linked/secret.md")


def test_special_files_are_refused_without_blocking(reader: Vault, vault: Path) -> None:
    os.mkfifo(vault / "wiki/pipe.md")

    with pytest.raises(VaultPathError):
        reader.read("wiki/pipe.md")


def test_missing_files_raise_file_not_found(reader: Vault) -> None:
    with pytest.raises(FileNotFoundError):
        reader.read("wiki/nope.md")


def test_large_files_are_refused(vault: Path) -> None:
    (vault / "wiki/big.md").write_text("x" * 101)

    with pytest.raises(VaultPathError, match="100 bytes"):
        Vault(vault, max_bytes=100).read("wiki/big.md")


def test_binary_files_are_refused(reader: Vault, vault: Path) -> None:
    (vault / "inbox/photo.jpg").write_bytes(b"\xff\xd8\xff")

    with pytest.raises(VaultPathError, match="UTF-8"):
        reader.read("inbox/photo.jpg")


def test_list_returns_sorted_visible_files(reader: Vault, vault: Path) -> None:
    (vault / "wiki/concepts").mkdir()
    (vault / "wiki/concepts/Tea.md").write_text("tea")
    (vault / "wiki/.hidden.md").write_text("hidden")
    (vault / "wiki/link.md").symlink_to(vault / "wiki/index.md")

    paths = [entry.path for entry in reader.list_files("wiki").entries]

    assert paths == sorted(paths)
    assert "wiki/concepts/Tea.md" in paths
    assert "wiki/.hidden.md" not in paths
    assert "wiki/link.md" not in paths


def test_list_says_when_it_left_files_out(reader: Vault) -> None:
    listing = reader.list_files("wiki", limit=2)

    assert len(listing.entries) == 2
    assert listing.total > 2


def test_list_can_page_through_results(reader: Vault) -> None:
    everything = reader.list_files("wiki").entries

    assert reader.list_files("wiki", offset=2).entries == everything[2:]


def test_list_of_a_missing_folder_is_empty(reader: Vault) -> None:
    assert reader.list_files("wiki/nothing").entries == []


def test_extra_folders_can_be_made_readable(vault: Path) -> None:
    (vault / "journal").mkdir()
    (vault / "journal/today.md").write_text("hi")

    assert Vault(vault, folders=("wiki", "journal")).read("journal/today.md").text == "hi"


def test_listing_a_symlinked_folder_is_refused(reader: Vault, vault: Path, tmp_path: Path) -> None:
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside/secret.md").write_text("secret")
    (vault / "wiki/linked").symlink_to(tmp_path / "outside")

    with pytest.raises(VaultPathError):
        reader.list_files("wiki/linked")


def test_a_caller_can_raise_the_limit_for_one_read(vault: Path) -> None:
    (vault / "wiki/big.md").write_text("x" * 101)

    assert len(Vault(vault, max_bytes=100).read("wiki/big.md", max_bytes=200).text) == 101


def test_a_folder_may_end_with_a_slash(vault: Path) -> None:
    assert Vault(vault).list_files("wiki/") == Vault(vault).list_files("wiki")


def test_accents_match_in_both_unicode_forms(tmp_path: Path) -> None:
    """A Mac may store `á` as two characters, while Claude writes one."""
    folder = tmp_path / unicodedata.normalize("NFD", "wiki/Fotografía")
    folder.mkdir(parents=True)
    (folder / unicodedata.normalize("NFD", "Cámara.md")).write_text("x")

    assert Vault(tmp_path).read("wiki/Fotografía/Cámara.md").text == "x"
    with pytest.raises(FileNotFoundError):
        Vault(tmp_path).read("wiki/Fotografía/Lente.md")


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS refuses names that aren't UTF-8")
def test_a_name_that_isnt_utf8_isnt_listed(tmp_path: Path) -> None:
    (tmp_path / "wiki").mkdir()
    (tmp_path / "wiki" / os.fsdecode(b"a\xf1o.md")).write_text("old zip")
    (tmp_path / "wiki/ok.md").write_text("ok")

    listing = Vault(tmp_path, folders=("wiki",)).list_files("wiki")

    assert [entry.path for entry in listing.entries] == ["wiki/ok.md"]
