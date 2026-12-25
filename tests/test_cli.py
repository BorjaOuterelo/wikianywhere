import io
import json
import os
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from wikianywhere import __version__
from wikianywhere.auth.passwords import verify_password
from wikianywhere.auth.store import AuthStore, StoredToken, hash_token
from wikianywhere.cli import main


@pytest.fixture(autouse=True)
def settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in [name for name in os.environ if name.startswith("WIKIANYWHERE_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("WIKIANYWHERE_VAULT", str(tmp_path / "vault"))
    monkeypatch.setenv("WIKIANYWHERE_STATE_DIR", str(tmp_path / "state"))


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as finished:
        main(["--version"])

    assert finished.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_init_creates_the_vault_once(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    assert main(["init"]) == 0
    assert (tmp_path / "vault/wiki/index.md").is_file()
    assert main(["init"]) == 0
    assert "already" in capsys.readouterr().out


def test_init_keeps_existing_notes(tmp_path: Path) -> None:
    (tmp_path / "vault").mkdir()
    (tmp_path / "vault/Diary.md").write_text("mine")

    assert main(["init"]) == 0
    assert (tmp_path / "vault/Diary.md").read_text() == "mine"


def test_hash_password_prints_only_the_hash(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("correct horse battery\n"))

    assert main(["hash-password"]) == 0

    assert verify_password("correct horse battery", capsys.readouterr().out.strip())


def test_short_passwords_are_refused(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("short\n"))

    assert main(["hash-password"]) == 1
    assert "12 characters" in capsys.readouterr().err


def test_create_token_prints_a_token_and_its_hash(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["create-token"]) == 0

    lines = dict(line.split(": ", 1) for line in capsys.readouterr().out.splitlines())
    assert hash_token(lines["Token"]) == lines["WIKIANYWHERE_TOKEN_HASH"]


def test_doctor_passes_on_a_ready_server(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WIKIANYWHERE_TOKEN_HASH", "a" * 64)
    main(["init"])

    assert main(["doctor"]) == 0
    assert "FAIL" not in capsys.readouterr().out


def test_doctor_names_what_is_wrong(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["doctor"]) == 1

    output = capsys.readouterr().out
    assert "FAIL credentials" in output
    assert "FAIL wiki" in output


def test_serve_explains_a_missing_vault(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WIKIANYWHERE_TOKEN_HASH", "a" * 64)

    assert main(["serve"]) == 1
    assert "wikianywhere init" in capsys.readouterr().err


def test_bad_settings_exit_with_a_message(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WIKIANYWHERE_PORT", "many")

    assert main(["doctor"]) == 1
    assert "WIKIANYWHERE_PORT" in capsys.readouterr().err


def test_stdio_speaks_mcp(tmp_path: Path) -> None:
    main(["init"])
    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"},
        },
    }

    process = subprocess.run(
        [sys.executable, "-m", "wikianywhere", "stdio"],
        input=json.dumps(request) + "\n",
        capture_output=True,
        check=True,
        text=True,
        timeout=30,
    )

    assert (
        json.loads(process.stdout.splitlines()[0])["result"]["serverInfo"]["name"] == "wikianywhere"
    )


def test_disconnect_all_cancels_every_connection(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    (tmp_path / "state").mkdir()
    with closing(AuthStore(tmp_path / "state/auth.sqlite3")) as store:
        store.save_token("phone", StoredToken("access", "grant-1", "claude", ["wiki:read"], 9e12))
        store.save_token("laptop", StoredToken("access", "grant-2", "code", ["wiki:read"], 9e12))

        assert main(["disconnect-all"]) == 0

        assert store.token("phone", "access") is None
        assert store.token("laptop", "access") is None
    assert "2" in capsys.readouterr().out


def test_disconnect_all_works_before_the_first_start(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["disconnect-all"]) == 0
    assert "0" in capsys.readouterr().out


def test_init_creates_every_wiki(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("WIKIANYWHERE_WIKIS", "bikes,finances")
    (tmp_path / "vault").mkdir()

    assert main(["init"]) == 0

    for name in ("bikes", "finances"):
        assert (tmp_path / "vault" / name / "wiki/index.md").is_file()
    assert not (tmp_path / "vault/wiki").exists()


def test_init_creates_the_folder_that_holds_the_wikis(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("WIKIANYWHERE_WIKIS", "bikes")

    assert main(["init"]) == 0
    assert (tmp_path / "vault/bikes/wiki/index.md").is_file()


@pytest.mark.parametrize("command", ["init", "serve"])
def test_a_wiki_cannot_hold_other_wikis(
    command: str,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("WIKIANYWHERE_TOKEN_HASH", "a" * 64)
    main(["init"])
    monkeypatch.setenv("WIKIANYWHERE_WIKIS", "bikes")

    assert main([command]) == 1
    assert "move" in capsys.readouterr().err
    assert not (tmp_path / "vault/bikes").exists()


def test_two_names_cannot_lead_to_one_wiki(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("WIKIANYWHERE_TOKEN_HASH", "a" * 64)
    monkeypatch.setenv("WIKIANYWHERE_WIKIS", "bikes")
    main(["init"])
    (tmp_path / "vault/finances").symlink_to(tmp_path / "vault/bikes")
    monkeypatch.setenv("WIKIANYWHERE_WIKIS", "bikes,finances")

    assert main(["serve"]) == 1
    assert "symbolic link" in capsys.readouterr().err


def test_serve_names_the_wiki_that_is_missing(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WIKIANYWHERE_TOKEN_HASH", "a" * 64)
    monkeypatch.setenv("WIKIANYWHERE_WIKIS", "bikes")
    main(["init"])
    monkeypatch.setenv("WIKIANYWHERE_WIKIS", "bikes,finances")

    assert main(["serve"]) == 1
    assert "finances" in capsys.readouterr().err


def test_doctor_checks_every_wiki(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WIKIANYWHERE_TOKEN_HASH", "a" * 64)
    monkeypatch.setenv("WIKIANYWHERE_WIKIS", "bikes")
    main(["init"])
    monkeypatch.setenv("WIKIANYWHERE_WIKIS", "bikes,finances")

    assert main(["doctor"]) == 1

    output = capsys.readouterr().out
    assert "ok   bikes: wiki" in output
    assert "FAIL finances: wiki" in output


@pytest.mark.skipif(os.geteuid() == 0, reason="root may write everywhere")
def test_init_explains_a_folder_that_it_cant_write(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    (tmp_path / "vault").mkdir(mode=0o500)

    assert main(["init"]) == 1
    assert "can't write in" in capsys.readouterr().err
