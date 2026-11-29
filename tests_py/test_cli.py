import json
import subprocess
import sys

import pytest

from faktura.env import Env
from workspace import cli, editor

LINE = {"name": "Usługi IT", "quantity": 168, "unit": "godz.", "net_price": "100,00", "vat": 23}


def test_paths_prints_where_everything_lives(ws, home, tmp_path, capsys):
    cli.main(["paths"], ws)
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"data:    {home}  (set KSEF_HOME to move it)"
    assert out[1] == f"config:  {home / 'config.json'}"
    assert out[2] == f"invoices:{home / 'invoices'}"
    assert out[3] == f"PDFs:    {tmp_path / 'out'}"


def test_paths_as_a_real_subprocess_needs_no_config(tmp_path):
    env = {"KSEF_HOME": str(tmp_path / "nowhere"), "HOME": str(tmp_path), "KSEF_OFFLINE": "1"}
    done = subprocess.run(
        [sys.executable, "-c", "from workspace.cli import main; main()", "paths"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0
    assert done.stdout.splitlines()[0] == f"data:    {tmp_path / 'nowhere'}  (set KSEF_HOME to move it)"


def test_help_and_unknown_commands(ws, capsys):
    cli.main(["help"], ws)
    assert capsys.readouterr().out.startswith("usage: ksef [command]")
    with pytest.raises(SystemExit) as e:
        cli.main(["frobnicate"], ws)
    assert e.value.code == 1 and "unknown command 'frobnicate'" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        cli.main(["--bogus"], ws)
    assert "usage: ksef" in capsys.readouterr().err


def test_run_prints_json_and_exits_1_on_failure(ws, tmp_path, capsys, monkeypatch):
    job = tmp_path / "job.json"
    job.write_text(json.dumps({"action": "generate", "issue_date": "2026-09-30", "lines": [LINE]}))
    cli.main(["run", str(job)], ws)
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True and out["summary"]["number"] == "1/09/2026"

    monkeypatch.setattr("sys.stdin", __import__("io").StringIO('{"action":"show","invoice":"9/09/2026"}'))
    with pytest.raises(SystemExit) as e:
        cli.main(["run", "-"], ws)
    assert e.value.code == 1
    assert json.loads(capsys.readouterr().out) == {"ok": False, "error": "no invoice '9/09/2026'"}


def test_json_mode_errors_are_json_too(ws, tmp_path, capsys):
    for args in (["run"], ["run", str(tmp_path / "missing.json")]):
        with pytest.raises(SystemExit) as e:
            cli.main(args, ws)
        assert e.value.code == 1
        assert json.loads(capsys.readouterr().out)["ok"] is False
    bad = tmp_path / "bad.json"
    bad.write_text('{"action":"explode"}')
    with pytest.raises(SystemExit):
        cli.main(["run", str(bad)], ws)
    assert "job JSON" in json.loads(capsys.readouterr().out)["error"]


def test_a_send_job_without_confirm_exits_1_with_the_plan(ws, stored, tmp_path, capsys, http):
    job = tmp_path / "job.json"
    job.write_text('{"action":"send","env":"prod"}')
    with pytest.raises(SystemExit) as e:
        cli.main(["run", str(job)], ws)
    out = json.loads(capsys.readouterr().out)
    assert e.value.code == 1 and out["confirm"] == "1/09/2026" and http.requests == []


def test_run_without_a_config_says_so(tmp_path, capsys):
    from workspace import Workspace

    job = tmp_path / "job.json"
    job.write_text('{"action":"list"}')
    with pytest.raises(SystemExit):
        cli.main(["run", str(job)], Workspace(tmp_path / "empty", user_home=tmp_path))
    assert "run `ksef config` first" in json.loads(capsys.readouterr().out)["error"]


def test_test_nip_prints_the_existing_one(ws, capsys):
    cli.main(["test-nip"], ws)
    assert capsys.readouterr().out == "5265877635\n"


def test_token_stores_through_the_token_store_and_creates_the_test_nip(ws, tokens, home, capsys):
    cli.main(["token"], ws)
    assert tokens.stored == [Env.PROD]
    assert "ap.ksef.mf.gov.pl" in capsys.readouterr().out
    cli.main(["token", "--env", "test"], ws)
    out = capsys.readouterr().out
    assert tokens.stored == [Env.PROD, Env.TEST] and "5265877635" in out and "already stored" in out
    cli.main(["token", "-e", "demo"], ws)
    assert tokens.stored[-1] == Env.DEMO
    with pytest.raises(SystemExit):
        cli.main(["token", "--env", "mars"], ws)
    assert "environment 'mars'" in capsys.readouterr().err


def test_the_first_run_writes_the_example_config_and_opens_the_editor(tmp_path, monkeypatch, capsys):
    from workspace import Workspace

    opened = []
    monkeypatch.setattr(editor, "edit", lambda path, command=None: opened.append(path))
    ws = Workspace(tmp_path / "fresh", user_home=tmp_path)
    cli.ensure_config(ws, interactive=True)
    assert opened == [ws.config_path] and ws.config().seller.name == "Jan Kowalski"
    assert "Created" in capsys.readouterr().out
    other = Workspace(tmp_path / "other", user_home=tmp_path)
    with pytest.raises(ValueError, match="run `ksef config` first"):
        cli.ensure_config(other, interactive=False)


def test_config_reopens_the_editor_until_the_file_parses(ws, home, monkeypatch, capsys):
    from workspace import shell

    edits = []
    example = (home / "config.json").read_text()

    def fake_edit(path, command=None):
        edits.append(command)
        if len(edits) == 1:
            path.write_text("{ broken")
        else:
            path.write_text(example)

    monkeypatch.setattr(editor, "edit", fake_edit)
    monkeypatch.setattr(shell, "ask", lambda prompt: "")
    cli.main(["config"], ws)
    assert len(edits) == 2
    assert "config saved" in capsys.readouterr().out


def test_config_gives_up_when_asked_to(ws, home, monkeypatch):
    from workspace import shell

    monkeypatch.setattr(editor, "edit", lambda path, command=None: path.write_text("{ broken"))
    monkeypatch.setattr(shell, "ask", lambda prompt: "n")
    with pytest.raises(SystemExit):
        cli.main(["config"], ws)


def test_the_menu_dispatches_and_quits(ws, monkeypatch, capsys):
    from workspace import shell

    answers = iter(["", "x", "t", "q"])
    monkeypatch.setattr(shell, "ask", lambda prompt: next(answers))
    shell.menu(ws, "http://127.0.0.1:1/", [Env.PROD])
    out = capsys.readouterr().out
    assert "ksef is running at http://127.0.0.1:1/" in out and "unknown choice 'x'" in out
    assert ws.tokens.has_token(Env.PROD)  # type: ignore[attr-defined]


def test_serve_starts_a_local_page_server_on_a_free_port(home, monkeypatch):
    monkeypatch.setenv("KSEF_TOKEN", "scratch")  # has_token needs no Keychain with an override
    import http.client

    from server import serve

    url, httpd = serve.start(0, test_envs=False)
    try:
        assert url.startswith("http://127.0.0.1:") and httpd.server_port != 0
        conn = http.client.HTTPConnection("127.0.0.1", httpd.server_port, timeout=5)
        conn.request("GET", "/api/nope")
        assert conn.getresponse().status == 404
        conn = http.client.HTTPConnection("127.0.0.1", httpd.server_port, timeout=5)
        conn.request("GET", "/api/state", headers={"Origin": "https://evil.example"})
        assert conn.getresponse().status == 403
        conn = http.client.HTTPConnection("127.0.0.1", httpd.server_port, timeout=5)
        conn.request("GET", "/api/state")  # KSEF_OFFLINE: no Keychain, config from the temp home
        reply = conn.getresponse()
        body = json.loads(reply.read())
        assert reply.status == 200 and body["envs"] == ["prod"] and body["tokens"] == {"prod": True}
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_ksef_test_envs_in_the_environment_works_like_the_flag(ws, monkeypatch):
    seen: list[bool] = []
    monkeypatch.setattr(cli, "serve", lambda _ws, *, open_page, test_envs: seen.append(test_envs))
    cli.main([], ws)
    monkeypatch.setenv("KSEF_TEST_ENVS", "1")
    cli.main([], ws)
    monkeypatch.delenv("KSEF_TEST_ENVS")
    cli.main(["--test-envs"], ws)
    assert seen == [False, True, True]
