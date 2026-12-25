"""One command checks any installed engine."""

import subprocess
import sys

import pytest


@pytest.mark.parametrize("engine", ["plain", "claude-obsidian"])
def test_one_command_checks_an_engine(engine: str) -> None:
    done = subprocess.run(  # noqa: S603 - our own module
        [sys.executable, "-m", "wikianywhere.testing", engine],
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0, done.stdout + done.stderr
    assert "passed" in done.stdout


def test_an_unknown_engine_is_explained() -> None:
    command = [sys.executable, "-m", "wikianywhere.testing", "fancy"]

    done = subprocess.run(command, capture_output=True, text=True, check=False)  # noqa: S603

    assert done.returncode != 0
    assert "there is no engine 'fancy'" in done.stdout + done.stderr
