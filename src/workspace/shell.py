"""The terminal side: while the browser page does invoices, sending and KSeF lookups, the terminal keeps what
needs a terminal: editing config.json (vim) and pasting a token into the Keychain (hidden input)."""

from __future__ import annotations

import contextlib
import webbrowser
from collections.abc import Sequence

from faktura.config import Config
from faktura.env import Env
from workspace import editor
from workspace.workspace import Workspace

MENU = """  o  open the page in the browser
  c  edit config (seller, buyers, defaults)
  t  store a KSeF token in the Keychain
  q  quit"""


def ask(prompt: str) -> str | None:
    """One trimmed line from stdin; None at end of input (^D)."""
    try:
        return input(prompt).strip()
    except EOFError:
        return None


def open_browser(url: str) -> None:
    if not webbrowser.open(url):
        raise ValueError(f"could not open a browser; open {url} yourself")


def menu(ws: Workspace, url: str, envs: Sequence[Env]) -> None:
    """Runs until `q` or end of input; the server keeps serving in the background meanwhile."""
    print(f"\nksef is running at {url}\n(the page stops working when you quit here)")
    while True:
        print(f"\n{MENU}")
        choice = ask("ksef> ")
        if choice is None:
            return
        try:
            match choice:
                case "o" | "open":
                    open_browser(url)
                case "c" | "config":
                    edit_config(ws)
                case "t" | "token":
                    token(ws, None, envs)
                case "q" | "quit" | "exit":
                    return
                case "":
                    pass
                case other:
                    raise ValueError(f"unknown choice '{other}'")
        except ValueError as e:
            print(f"error: {e}")


def edit_config(ws: Workspace) -> None:
    """Opens config.json until it parses."""
    path = ws.config_path
    editor_command = None
    with contextlib.suppress(ValueError):  # a broken file opens in TextEdit to be fixed
        editor_command = ws.config().editor
    while True:
        editor.edit(path, editor_command)
        try:
            config = ws.config()
        except ValueError as e:
            print(f"error: {e}")
            again = ask("open it again to fix? [Y/n] ") or ""
            if again.lower() == "n":
                raise ValueError("config.json is still broken; the previous version stays in use") from None
            continue
        warn_config(config)
        print(f"config saved: {path}")
        return


def warn_config(config: Config) -> None:
    for problem in config.problems():
        print(f"config warning: {problem}")


def token(ws: Workspace, env: Env | None, envs: Sequence[Env]) -> None:
    """Asks which environment only when more than one is in use."""
    if env is None:
        if len(envs) == 1:
            env = envs[0]
        else:
            answer = ask("token for which environment (test/demo/prod): ")
            if answer is None:
                raise ValueError("cancelled")
            if not answer:
                raise ValueError("no environment given, nothing stored")
            env = Env(answer)
    if env == Env.TEST:
        nip = ws.ensure_test_nip()
        print(f"Your NIP for the test environment: {nip} (test_nip in config.json)")
        print('In the web app choose "Zaloguj uwierzytelnieniem testowym" and use this NIP everywhere.')
    print(
        f"Generate a token in {env.web_app_url} "
        "(Tokeny > Generuj token, permissions: wystawianie i przeglądanie faktur)."
    )
    if ws.tokens.has_token(env):
        print(f"(a {env.value} token is already stored; this replaces it)")
    ws.tokens.store(env)
    print(f"stored in the Keychain as service 'ksef-cli', account '{env.value}'")
