from pathlib import Path

import pytest

from wikianywhere.auth.passwords import hash_password
from wikianywhere.config import ConfigError, Settings

HASH = hash_password("correct horse battery")


def load(**environment: str) -> Settings:
    return Settings.from_environment({"WIKIANYWHERE_PASSWORD_HASH": HASH, **environment})


def test_defaults_listen_only_on_this_machine() -> None:
    settings = load()

    assert settings.host == "127.0.0.1"
    assert settings.public_url == "http://127.0.0.1:8765"


def test_reads_every_setting() -> None:
    settings = load(
        WIKIANYWHERE_VAULT="/data/vault",
        WIKIANYWHERE_STATE_DIR="/data/state",
        WIKIANYWHERE_HOST="0.0.0.0",  # noqa: S104 - what a container uses
        WIKIANYWHERE_PORT="9000",
        WIKIANYWHERE_PUBLIC_URL="https://wiki.example.com/",
        WIKIANYWHERE_FOLDERS="wiki, inbox, journal",
        WIKIANYWHERE_ALLOWED_REDIRECTS="https://a.example/cb,https://b.example/cb",
    )

    assert settings.vault == Path("/data/vault")
    assert settings.state_dir == Path("/data/state")
    assert settings.port == 9000
    assert settings.public_url == "https://wiki.example.com"
    assert settings.mcp_url == "https://wiki.example.com/mcp"
    assert settings.folders == ("wiki", "inbox", "journal")
    assert settings.allowed_redirects == ("https://a.example/cb", "https://b.example/cb")


def test_one_vault_is_the_default() -> None:
    assert load(WIKIANYWHERE_VAULT="/data/vault").vaults == {"vault": Path("/data/vault")}


def test_several_wikis_are_folders_inside_the_vault_folder() -> None:
    settings = load(WIKIANYWHERE_VAULT="/data", WIKIANYWHERE_WIKIS="bikes, finances, economía-2")

    assert settings.vaults == {
        "bikes": Path("/data/bikes"),
        "finances": Path("/data/finances"),
        "economía-2": Path("/data/economía-2"),
    }


def test_refuses_to_start_without_credentials() -> None:
    with pytest.raises(ConfigError, match="WIKIANYWHERE_PASSWORD_HASH"):
        Settings.from_environment({}).require_credentials()


def test_a_token_alone_is_enough() -> None:
    Settings.from_environment({"WIKIANYWHERE_TOKEN_HASH": "a" * 64}).require_credentials()


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("WIKIANYWHERE_PORT", "many"),
        ("WIKIANYWHERE_PORT", "0"),
        ("WIKIANYWHERE_PUBLIC_URL", "http://wiki.example.com"),
        ("WIKIANYWHERE_PUBLIC_URL", "wiki.example.com"),
        ("WIKIANYWHERE_PUBLIC_URL", "https://wiki.example.com/path"),
        ("WIKIANYWHERE_PASSWORD_HASH", "my actual password"),
        ("WIKIANYWHERE_TOKEN_HASH", "my actual token"),
        ("WIKIANYWHERE_FOLDERS", "../elsewhere"),
        ("WIKIANYWHERE_FOLDERS", "wiki,.vault-meta"),
        ("WIKIANYWHERE_FOLDERS", "inbox"),
        ("WIKIANYWHERE_WIKIS", "bikes,../finances"),
        ("WIKIANYWHERE_WIKIS", "bikes,.hidden"),
        ("WIKIANYWHERE_WIKIS", "bikes,home/garden"),
        ("WIKIANYWHERE_WIKIS", "bikes,Bikes"),
        ("WIKIANYWHERE_WIKIS", ","),
    ],
)
def test_bad_values_name_the_setting(name: str, value: str) -> None:
    with pytest.raises(ConfigError, match=name):
        load(**{name: value})


def test_misspelled_settings_are_reported() -> None:
    with pytest.raises(ConfigError, match="WIKIANYWHERE_PASWORD_HASH"):
        load(WIKIANYWHERE_PASWORD_HASH="x")


def test_secrets_can_come_from_files(tmp_path: Path) -> None:
    (tmp_path / "hash").write_text(f"{HASH}\n")

    settings = Settings.from_environment(
        {"WIKIANYWHERE_PASSWORD_HASH_FILE": str(tmp_path / "hash")}
    )

    assert settings.password_hash == HASH


def test_a_missing_secret_file_is_reported(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="WIKIANYWHERE_PASSWORD_HASH_FILE"):
        Settings.from_environment({"WIKIANYWHERE_PASSWORD_HASH_FILE": str(tmp_path / "none")})


def test_secrets_stay_out_of_logs() -> None:
    assert HASH not in repr(load())
