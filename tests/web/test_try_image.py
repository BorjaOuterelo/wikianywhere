"""The trial before a release must notice what a user would notice."""

from pathlib import Path

import pytest
from scripts.try_image import TrialError, try_server

from tests.web.conftest import TOKEN, Running
from wikianywhere.engines.base import BusyError, Found
from wikianywhere.engines.plain import PlainEngine


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    """Return a new wiki, as the image makes it."""
    PlainEngine(tmp_path / "vault", tmp_path / "seed").create()
    return tmp_path / "vault"


@pytest.mark.anyio
async def test_a_working_server_passes(app: Running, capsys: pytest.CaptureFixture[str]) -> None:
    await try_server(app.url, TOKEN)

    assert "4 of 4 saves at the same time" in capsys.readouterr().out


@pytest.mark.anyio
async def test_a_failed_save_fails_the_trial(app: Running, monkeypatch: pytest.MonkeyPatch) -> None:
    def busy(*_: object, **__: object) -> None:
        raise BusyError("another change is being written")

    monkeypatch.setattr(PlainEngine, "apply", busy)

    with pytest.raises(TrialError, match="busy with another change"):
        await try_server(app.url, TOKEN)


@pytest.mark.anyio
async def test_a_page_that_search_misses_fails_the_trial(
    app: Running, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(PlainEngine, "search", lambda *_, **__: Found([], []))

    with pytest.raises(TrialError, match="did not find"):
        await try_server(app.url, TOKEN)
