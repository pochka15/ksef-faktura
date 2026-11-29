import subprocess
import sys

from samples import sample
from workspace import ops


def run(home, tmp_path) -> subprocess.CompletedProcess[str]:
    env = {"KSEF_HOME": str(home), "HOME": str(tmp_path / "home"), "KSEF_OFFLINE": "1"}
    return subprocess.run([sys.executable, "-m", "workspace.check"], env=env, capture_output=True, text=True)


def test_check_reports_ok_and_problems(ws, home, tmp_path):
    ops.generate(ws, sample())
    ok = run(home, tmp_path)
    assert ok.returncode == 0 and ok.stdout == f"ok · config and 1 invoice(s) in {home}\n"

    config = home / "config.json"
    config.write_text(config.read_text().replace('"default_buyer": "client"', '"default_buyer": "nobody"'))
    bad = run(home, tmp_path)
    assert bad.returncode == 1
    assert bad.stdout == "config.json: default_buyer 'nobody' is not in buyers\n"
    config.write_text(config.read_text().replace('"default_buyer": "nobody"', '"default_buyer": "client"'))

    invoice = home / "invoices" / "1-09-2026" / "invoice.json"
    invoice.write_text(invoice.read_text().replace('"nip": "1111111111"', '"nip": "123"'))
    bad = run(home, tmp_path)
    assert bad.returncode == 1
    assert "invoices/1-09-2026: buyer NIP '123' is not valid" in bad.stdout

    invoice.write_text("{}")
    bad = run(home, tmp_path)
    assert bad.returncode == 1 and bad.stdout.startswith(f"invoices/1-09-2026: {invoice}: ")

    invoice.unlink()
    assert run(home, tmp_path).stdout == f"ok · config and 0 invoice(s) in {home}\n"


def test_check_flags_an_xml_that_is_not_fa3(ws, home, tmp_path):
    stored = ops.generate(ws, sample()).stored
    stored.xml_path.write_text("<Faktura/>")
    bad = run(home, tmp_path)
    assert bad.returncode == 1 and "FA(3) schema" in bad.stdout


def test_check_without_a_config(tmp_path):
    bad = run(tmp_path / "empty", tmp_path)
    assert bad.returncode == 1 and "run `ksef config`" in bad.stdout
