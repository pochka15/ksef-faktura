"""The `ksef` command. Without a command it starts the page and keeps a small terminal menu; the other commands
are the ones that need a terminal (config, token) or give scripts a JSON interface (`run`)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from faktura.config import Config
from faktura.env import Env
from workspace import editor, job, shell
from workspace.example import example_config
from workspace.store import read, write
from workspace.workspace import Workspace

USAGE = """\
usage: ksef [command]
  (none) [--no-open]             start the page in the browser (invoices, sending, KSeF) + a small menu here
         [--test-envs]           also offer the KSeF test and demo environments (default: production only;
                                 KSEF_TEST_ENVS=1 does the same)
  config                         edit config.json (seller, buyers, defaults)
  token [--env E]                store a KSeF token in the macOS Keychain (default prod; E: test|demo|prod)
  test-nip                       show/create the fake NIP for the test environment
  run <job.json | ->             one JSON action in, JSON result out (see tutorials/05-json-mode.md)
  paths                          where config, invoices and PDFs live

environment: KSEF_HOME moves the data folder, KSEF_PORT fixes the page's port (default: a free one)"""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):  # type: ignore[override]
        raise ValueError(f"{message}\n{USAGE}")


def _parser() -> argparse.ArgumentParser:
    p = _Parser(prog="ksef", add_help=False)
    p.add_argument("command", nargs="?", default="")
    p.add_argument("source", nargs="?")
    p.add_argument("--no-open", action="store_true")
    p.add_argument("--test-envs", action="store_true")
    p.add_argument("--env", "-e")
    p.add_argument("-h", "--help", action="store_true")
    return p


def main(argv: Sequence[str] | None = None, ws: Workspace | None = None) -> None:
    args = list(sys.argv[1:] if argv is None else argv)
    json_mode = bool(args) and args[0] == "run"
    try:
        run(args, ws)
    except ValueError as e:
        print(
            json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False) if json_mode else f"error: {e}",
            file=sys.stdout if json_mode else sys.stderr,
        )
        sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(130)


def run(args: list[str], ws: Workspace | None = None) -> None:
    opts = _parser().parse_args(args)
    command = opts.command
    if opts.help or command in ("help", "-h", "--help"):
        print(USAGE)
        return
    ws = ws or Workspace()
    if command == "paths":
        return paths(ws)
    if command not in ("", "config", "token", "test-nip", "run"):
        raise ValueError(f"unknown command '{command}'\n{USAGE}")
    test_envs = opts.test_envs or os.environ.get("KSEF_TEST_ENVS") == "1"
    envs = list(Env) if test_envs else [Env.PROD]
    ensure_config(ws, interactive=command in ("", "config"))
    match command:
        case "":
            serve(ws, open_page=not opts.no_open, test_envs=test_envs)
        case "config":
            shell.edit_config(ws)
        case "token":
            shell.token(ws, Env(opts.env) if opts.env else None, envs)
        case "test-nip":
            print(ws.ensure_test_nip())
        case "run":
            if opts.source is None:
                raise ValueError("usage: ksef run <job.json | ->")
            text = sys.stdin.read() if opts.source == "-" else read(Path(opts.source))
            result = job.run(ws, job.parse(text))
            print(json.dumps(result, indent=2, ensure_ascii=False))
            if result.get("ok") is not True:
                sys.exit(1)


def serve(ws: Workspace, *, open_page: bool, test_envs: bool) -> None:
    from server import serve as server

    shell.warn_config(ws.config())
    os.environ["KSEF_HOME"] = str(ws.home)  # the server builds its own Workspace per request
    port = int(os.environ.get("KSEF_PORT") or 0)
    try:
        url, _httpd = server.start(port, test_envs)
    except OSError as e:
        raise ValueError(f"cannot start the local server: {e}") from None
    if open_page:
        shell.open_browser(url)
    shell.menu(ws, url, list(Env) if test_envs else [Env.PROD])


def ensure_config(ws: Workspace, *, interactive: bool) -> None:
    """First run: write the example config and open it, so the next steps have real data."""
    path = ws.config_path
    if path.exists():
        return
    if not interactive:
        raise ValueError(f"no config yet at {path}: run `ksef config` first")
    write(path, example_config())
    print(
        f"Created {path} with example data. Replace it with your details (seller = you, buyers = your clients)."
    )
    editor.edit(path, None)
    ws.config()


def paths(ws: Workspace) -> None:
    print(f"data:    {ws.home}  (set KSEF_HOME to move it)")
    print(f"config:  {ws.config_path}")
    print(f"invoices:{ws.invoices_dir}")
    try:
        config: Config = ws.config()
    except ValueError:
        return
    print(f"PDFs:    {config.output_path(ws.user_home)}")


if __name__ == "__main__":
    main()
