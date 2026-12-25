"""The trial before a release must notice what a user would notice."""

import pytest
from scripts.try_image import TrialError, try_server

from tests.web.conftest import TOKEN, Running
from wikianywhere.core import Core, CoreError
from wikianywhere.search import Search


@pytest.mark.anyio
async def test_a_working_server_passes(app: Running, capsys: pytest.CaptureFixture[str]) -> None:
    await try_server(app.url, TOKEN)

    assert "4 of 4 saves at the same time" in capsys.readouterr().out


@pytest.mark.anyio
async def test_a_failed_save_fails_the_trial(app: Running, monkeypatch: pytest.MonkeyPatch) -> None:
    def busy(*_: object, **__: object) -> None:
        raise CoreError("LOCK_TIMEOUT", "another writer is busy")

    monkeypatch.setattr(Core, "apply", busy)

    with pytest.raises(TrialError, match="LOCK_TIMEOUT"):
        await try_server(app.url, TOKEN)


@pytest.mark.anyio
async def test_a_page_that_search_misses_fails_the_trial(
    app: Running, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Search, "query", lambda *_, **__: [])

    with pytest.raises(TrialError, match="did not find"):
        await try_server(app.url, TOKEN)
