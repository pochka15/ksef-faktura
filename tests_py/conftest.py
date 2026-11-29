"""Every test runs on a temp data folder with fakes: no network, no Keychain, no real `~/.config/ksef`."""

import json
import os
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from faktura.env import Env
from ksef_api import FakeTransport
from samples import EXAMPLE_CONFIG, sample
from workspace import Workspace, ops
from workspace import keychain as keychain_module

TODAY = date(2026, 10, 8)
NOW = datetime(2026, 10, 8, 12, 0, 0, tzinfo=UTC)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "server.settings")


class FakeTokens:
    def __init__(self, tokens: dict[str, str] | None = None) -> None:
        self.tokens = tokens if tokens is not None else {"prod": "prod-token", "test": "test-token"}
        self.stored: list[Env] = []

    def token(self, env: Env) -> str:
        if env.value not in self.tokens:
            raise ValueError(f"no KSeF {env.value} token in the Keychain")
        return self.tokens[env.value]

    def has_token(self, env: Env) -> bool:
        return env.value in self.tokens

    def store(self, env: Env) -> None:
        self.stored.append(env)
        self.tokens[env.value] = "stored"


@pytest.fixture(autouse=True)
def hermetic(tmp_path, monkeypatch):
    monkeypatch.setenv("KSEF_HOME", str(tmp_path / "ksef"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("KSEF_OFFLINE", "1")
    monkeypatch.delenv("KSEF_TOKEN", raising=False)
    monkeypatch.delenv("KSEF_PORT", raising=False)

    def no_keychain(*args, **kwargs):
        raise AssertionError(f"tests must not run `security {' '.join(args)}`")

    monkeypatch.setattr(keychain_module, "_security", no_keychain)


@pytest.fixture
def home(tmp_path) -> Path:
    """A data folder with the example config (PDFs go to `out/`, a test NIP is set)."""
    folder = tmp_path / "ksef"
    folder.mkdir()
    config = json.loads(EXAMPLE_CONFIG.read_text(encoding="utf-8"))
    config["output_dir"] = str(tmp_path / "out")
    config["test_nip"] = "5265877635"
    (folder / "config.json").write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n")
    return folder


@pytest.fixture
def http() -> FakeTransport:
    return FakeTransport()


@pytest.fixture
def tokens() -> FakeTokens:
    return FakeTokens()


@pytest.fixture
def opened() -> list[Path]:
    return []


@pytest.fixture
def ws(home, tmp_path, http, tokens, opened) -> Workspace:
    return Workspace(
        home,
        user_home=tmp_path / "home",
        today=TODAY,
        clock=lambda: NOW,
        transport=lambda: http,
        tokens=tokens,
        opener=opened.append,
    )


@pytest.fixture
def stored(ws):
    """The sample invoice 1/09/2026, generated into the workspace."""
    return ops.generate(ws, sample()).stored
