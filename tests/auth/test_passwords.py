import pytest

from wikianywhere.auth.passwords import PasswordHashError, hash_password, verify_password


def test_the_right_password_matches() -> None:
    assert verify_password("correct horse", hash_password("correct horse"))


def test_a_wrong_password_does_not() -> None:
    assert not verify_password("wrong", hash_password("correct horse"))


def test_the_same_password_hashes_differently_each_time() -> None:
    assert hash_password("correct horse") != hash_password("correct horse")


def test_hashes_are_safe_in_compose_files() -> None:
    # Docker Compose expands `$`, and `#` starts a comment in .env files.
    assert not set("$#'\" ") & set(hash_password("correct horse"))


@pytest.mark.parametrize("value", ["", "plaintext", "scrypt:1:2", "md5:1:1:1:aa:bb"])
def test_malformed_hashes_are_reported(value: str) -> None:
    with pytest.raises(PasswordHashError):
        verify_password("anything", value)
