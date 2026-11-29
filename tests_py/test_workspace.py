import json
from datetime import date

import pytest

from faktura import ids
from faktura.env import Env
from faktura.model import Invoice
from faktura.xml import fa3
from ksef_api import Response, Sent
from ksef_script import send
from samples import sample
from workspace import Workspace, WorkspaceError, ops
from workspace.store import write
from workspace.views import summary


def test_generate_keeps_the_invoice_xml_and_pdf(ws, home, tmp_path):
    g = ops.generate(ws, sample())
    folder = home / "invoices" / "1-09-2026"
    assert sorted(p.name for p in folder.iterdir()) == ["invoice.json", "invoice.xml"]
    assert g.pdf == tmp_path / "out" / "Faktura 1-09-2026.pdf"
    assert g.pdf.read_bytes().startswith(b"%PDF")
    stored = ws.find(None)
    assert stored.invoice.created_at.isoformat() == "2026-10-08T12:00:00+00:00", "creation time is stamped"
    assert stored.xml() == fa3(stored.invoice)
    assert Invoice.model_validate_json((folder / "invoice.json").read_text()) == stored.invoice
    assert ops.validate_stored(ws, stored).is_ok
    assert ws.last_lines() == ("1/09/2026", sample().lines)


def test_the_stored_invoice_json_is_the_rust_layout(ws, stored):
    data = json.loads((stored.dir / "invoice.json").read_text())
    assert "currency" not in data, "PLN is the default and left out"
    assert data["number"] == "1/09/2026" and data["created_at"].endswith("Z")
    assert (stored.dir / "invoice.json").read_text().endswith("}\n")


def test_find_and_numbering(ws, stored):
    assert ws.find("1-09-2026").invoice.number == "1/09/2026"
    assert ws.find(" 1/09/2026 ").dir == stored.dir
    with pytest.raises(WorkspaceError, match="no invoice 'nope'"):
        ws.find("nope")
    assert ws.next_number(date(2026, 9, 30)) == "2/09/2026"
    assert ws.next_number(date(2026, 10, 1)) == "1/10/2026"
    assert ws.exists("1/09/2026") and not ws.exists("2/09/2026")


def test_no_invoices_yet(ws):
    with pytest.raises(WorkspaceError, match="no invoices yet"):
        ws.find()
    assert ws.invoices() == [] and ws.last_lines() is None
    assert ws.next_number(date(2026, 9, 30)) == "1/09/2026"


def test_an_invalid_invoice_writes_nothing(ws, home):
    bad = sample()
    bad.buyer.nip = "123"
    with pytest.raises(ValueError, match="buyer NIP"):
        ops.generate(ws, bad)
    assert not (home / "invoices").exists()


def test_writes_only_changed_files(tmp_path):
    path = tmp_path / "a" / "b.txt"
    assert write(path, "x") is True
    before = path.stat().st_mtime_ns
    assert write(path, "x") is False
    assert path.stat().st_mtime_ns == before
    assert write(path, b"y") is True


def test_regenerating_forgets_test_sends_but_a_prod_invoice_is_locked(ws, stored, http, tokens):
    http.replies.extend(Response(s, b) for s, b in send())
    record = ops.send(ws, stored, Env.TEST, lambda _m: None)
    assert stored.sent(Env.TEST) == record
    ops.generate(ws, sample())
    assert stored.sent(Env.TEST) is None, "a regenerated invoice forgets test sends"
    assert not (stored.dir / "upo-test.xml").exists()

    prod = Sent(ksef_number="P", session_reference="S", invoice_reference="I")
    ws.record_sent(stored, Env.PROD, prod, "1/09/2026", ws.clock())
    before = (stored.dir / "invoice.json").read_bytes()
    with pytest.raises(ValueError, match="already in KSeF prod as P"):
        ops.generate(ws, sample())
    assert (stored.dir / "invoice.json").read_bytes() == before
    assert summary(ws.find()).sent == {"prod": "P"}


def test_an_unreadable_sent_record_is_an_error_not_unsent(ws, stored):
    prod = Sent(ksef_number="P", session_reference="S", invoice_reference="I")
    ws.record_sent(stored, Env.PROD, prod, "1/09/2026", ws.clock())
    path = stored.dir / "sent-prod.json"
    path.write_text(path.read_text().replace('"ksef_number"', '"ksef_numer"'))
    with pytest.raises(WorkspaceError, match=r"sent-prod\.json.*do not delete it"):
        stored.sent(Env.PROD)
    with pytest.raises(WorkspaceError, match=r"sent-prod\.json"):
        ops.generate(ws, sample())
    with pytest.raises(WorkspaceError, match=r"sent-prod\.json"):
        ops.plan_send(ws, stored, Env.PROD)


def test_the_config_is_loaded_fresh_and_smart_quotes_are_repaired(ws, home):
    text = (home / "config.json").read_text()
    (home / "config.json").write_text(text.replace('"language": "pl"', "“language”: “en”"))
    assert ws.config().language == "en"
    assert '"language": "en"' in (home / "config.json").read_text()


def test_ensure_test_nip_keeps_an_existing_one_and_creates_a_valid_one(ws, home):
    assert ws.ensure_test_nip() == "5265877635"
    data = json.loads((home / "config.json").read_text())
    del data["test_nip"]
    (home / "config.json").write_text(json.dumps(data))
    nip = ws.ensure_test_nip()
    assert ids.nip_is_valid(nip) and json.loads((home / "config.json").read_text())["test_nip"] == nip


def test_missing_config_names_the_fix(tmp_path):
    with pytest.raises(ValueError, match="run `ksef config`"):
        Workspace(tmp_path / "empty").config()


def test_the_default_home_follows_ksef_home(monkeypatch, tmp_path):
    monkeypatch.setenv("KSEF_HOME", str(tmp_path / "elsewhere"))
    assert Workspace().home == tmp_path / "elsewhere"
    monkeypatch.delenv("KSEF_HOME")
    assert Workspace(user_home=tmp_path).home == Workspace().home == tmp_path / "home" / ".config" / "ksef"


def test_a_caching_workspace_reads_the_invoices_once_until_it_saves(home, monkeypatch):
    from workspace import workspace as workspace_module

    ws = Workspace(home, today=date(2026, 10, 8), cache_invoices=True)
    ops.generate(ws, sample())
    loads: list[object] = []
    real = workspace_module.load_invoice
    monkeypatch.setattr(workspace_module, "load_invoice", lambda p: loads.append(p) or real(p))
    ws.find(), ws.exists("1/09/2026"), ws.next_number(date(2026, 9, 30))
    assert len(loads) == 1
    second = sample().model_copy(update={"number": "2/09/2026"})
    ops.generate(ws, second)
    assert ws.exists("2/09/2026"), "saving drops the cache"
