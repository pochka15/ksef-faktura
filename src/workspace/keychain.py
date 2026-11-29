"""KSeF tokens live in the macOS Keychain (service `ksef-cli`, account = environment), exactly where the Rust
app kept them. Nothing writes a token to disk; `security` prompts for the value itself, so it never passes
through this process. `KSEF_TOKEN` overrides the Keychain, e.g. for one-off runs on another machine."""

from __future__ import annotations

import os
import subprocess
from typing import Protocol

from faktura.env import Env

SERVICE = "ksef-cli"


class TokenStore(Protocol):
    def token(self, env: Env) -> str:
        """The stored token; raises `ValueError` saying what to do when there is none."""
        ...

    def has_token(self, env: Env) -> bool: ...

    def store(self, env: Env) -> None:
        """Interactive: asks for the token (hidden) and stores or replaces it."""
        ...


def _security(*args: str, capture: bool = True) -> subprocess.CompletedProcess[str]:
    """The only place that runs `security`; tests replace it so no test can reach the Keychain. With
    `KSEF_OFFLINE=1` (scratch servers) it never runs."""
    if os.environ.get("KSEF_OFFLINE") == "1":
        raise ValueError("offline mode (KSEF_OFFLINE=1): the Keychain is not used")
    try:
        return subprocess.run(["security", *args], capture_output=capture, text=True, check=False)
    except OSError as e:
        raise ValueError(f"cannot run `security` ({e}); set KSEF_TOKEN instead") from None


class MacKeychain:
    def token(self, env: Env) -> str:
        override = os.environ.get("KSEF_TOKEN", "").strip()
        if override:
            return override
        done = _security("find-generic-password", "-s", SERVICE, "-a", env.value, "-w")
        if done.returncode != 0:
            raise ValueError(
                f"no KSeF {env.value} token in the Keychain: run `ksef token --env {env.value}` (see tutorials/)"
            )
        return done.stdout.strip()

    def has_token(self, env: Env) -> bool:
        if os.environ.get("KSEF_TOKEN", "").strip():
            return True
        try:
            return _security("find-generic-password", "-s", SERVICE, "-a", env.value).returncode == 0
        except ValueError:
            return False

    def store(self, env: Env) -> None:
        print(f"Paste the KSeF {env.value} token when asked (input is hidden, asked twice).")
        done = _security(
            "add-generic-password",
            "-U",
            "-s",
            SERVICE,
            "-a",
            env.value,
            "-l",
            f"KSeF token ({env.value})",
            "-w",
            capture=False,
        )
        if done.returncode != 0:
            raise ValueError("the Keychain did not store the token (passwords did not match?)")
