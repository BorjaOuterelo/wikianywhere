"""Run the real application on a real port."""

import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import httpx2
import pytest
import uvicorn

from wikianywhere.app import build_app
from wikianywhere.auth.passwords import hash_password
from wikianywhere.auth.store import hash_token
from wikianywhere.config import Settings

PASSWORD = "correct horse battery staple"
TOKEN = "static-token-for-tests"


@dataclass
class Running:
    url: str
    http: httpx2.Client


@pytest.fixture(scope="session")
def password_hash() -> str:
    return hash_password(PASSWORD)


@pytest.fixture
def app(vault: Path, tmp_path: Path, password_hash: str) -> Iterator[Running]:
    config = uvicorn.Config("unused", host="127.0.0.1", port=0, log_config=None)
    socket = config.bind_socket()
    port = socket.getsockname()[1]
    settings = replace(
        Settings.from_environment({"WIKIANYWHERE_PORT": str(port)}),
        vault=vault,
        state_dir=tmp_path / "state",
        password_hash=password_hash,
        token_hash=hash_token(TOKEN),
    )
    config.app = build_app(settings)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, kwargs={"sockets": [socket]})
    thread.start()
    while not server.started:
        time.sleep(0.01)
    with httpx2.Client(base_url=settings.public_url) as http:
        yield Running(settings.public_url, http)
    server.should_exit = True
    thread.join()
