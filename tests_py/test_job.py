import json

import pytest

from faktura.env import Env
from faktura.i18n import Lang
from ksef_api import Response
from ksef_script import KSEF_NUMBER, send
from workspace import job
from workspace.job import Compare, Fetch, Generate, List, Send

LINE = {"name": "Usługi IT", "quantity": 168, "unit": "godz.", "net_price": "100,00", "vat": 23}


def go(ws, **body):
    return job.run(ws, job.parse(json.dumps(body)))


def test_parses_every_action():
    g = job.parse(
        json.dumps(
            {
                "action": "generate",
                "buyer": "client",
                "language": "en",
                "issue_date": "2026-10-31",
                "lines": [LINE],
            }
        )
    )
    assert isinstance(g, Generate) and g.language == Lang.EN
    assert g.lines[0].quantity.xml() == "168" and g.lines[0].net_price.xml() == "100.00"
    assert isinstance(job.parse('{"action":"list"}'), List)
    s = job.parse('{"action":"send","env":"prod","confirm":"1/10/2026"}')
    assert isinstance(s, Send) and s.env == Env.PROD
    assert isinstance(job.parse('{"action":"fetch","env":"prod","days":30}'), Fetch)
    assert isinstance(job.parse('{"action":"compare","invoice":"1/10/2026","reference":"x.xml"}'), Compare)
    web = {
        "name": "Web design",
        "quantity": "156,2",
        "unit": "godz",
        "net_price": 25,
        "vat": "np I",
        "pkwiu": "62.10.B",
    }
    rate = {"rate": "4.3128", "table": "147/A/NBP/2026", "date": "2026-07-31"}
    eur = job.parse(
        json.dumps({"action": "generate", "currency": "EUR", "exchange_rate": rate, "lines": [web]})
    )
    assert isinstance(eur, Generate) and eur.exchange_rate is not None
    assert eur.exchange_rate.rate.xml() == "4.3128" and eur.lines[0].pkwiu == "62.10.B"


def test_env_is_required_and_typos_are_rejected():
    with pytest.raises(ValueError, match="env"):
        job.parse('{"action":"fetch","days":30}')
    with pytest.raises(ValueError, match="env"):
        job.parse('{"action":"send"}')
    with pytest.raises(ValueError, match="linez"):
        job.parse('{"action":"generate","linez":[]}')
    with pytest.raises(ValueError, match="explode"):
        job.parse('{"action":"explode"}')
    with pytest.raises(ValueError, match=r"^job JSON: "):
        job.parse("not json")
    with pytest.raises(ValueError):
        job.parse(json.dumps({"action": "generate", "lines": [{**LINE, "vat": "zw"}]}))


def test_generate_dry_run_writes_nothing(ws, home):
    r = go(ws, action="generate", issue_date="2026-09-30", lines=[LINE], dry_run=True)
    assert r["ok"] is True and r["dry_run"] is True and r["errors"] == []
    assert r["invoice"]["number"] == "1/09/2026" and "1/09/2026" in r["preview"]
    assert not (home / "invoices").exists()


def test_generate_writes_pdf_and_xml_and_summarises(ws, tmp_path):
    r = go(ws, action="generate", issue_date="2026-09-30", lines=[LINE])
    assert r["ok"] is True
    assert r["pdf"] == str(tmp_path / "out" / "Faktura 1-09-2026.pdf")
    assert r["xml"].endswith("invoices/1-09-2026/invoice.xml")
    assert r["summary"]["number"] == "1/09/2026" and r["summary"]["gross_text"] == "20\u00a0664,00"
    assert r["summary"]["sent"] == {} and r["summary"]["corrects"] is None
    again = go(ws, action="generate", issue_date="2026-09-30", from_last=True)
    assert (
        again["ok"] is True and again["summary"]["number"] == "2/09/2026" and again["summary"]["lines"] == 1
    )


def test_generate_mistakes_become_error_results(ws):
    r = go(ws, action="generate", issue_date="2026-09-30")
    assert r["ok"] is False and "no lines" in r["error"]
    r = go(ws, action="generate", buyer="nobody", lines=[LINE])
    assert r["ok"] is False and "no buyer 'nobody'" in r["error"]


def test_a_foreign_currency_without_a_rate_asks_nbp_through_the_transport(ws, http):
    nbp = {
        "table": "A",
        "currency": "euro",
        "code": "EUR",
        "rates": [{"no": "147/A/NBP/2026", "effectiveDate": "2026-07-31", "mid": 4.3128}],
    }
    http.replies.append(Response(200, json.dumps(nbp)))
    lines = [{**LINE, "vat": "np I"}]
    r = go(ws, action="generate", buyer="uk", sale_date="2026-08-01", issue_date="2026-09-07", lines=lines)
    assert http.requests[0].url.startswith("https://api.nbp.pl/api/exchangerates/rates/a/eur/")
    assert r["ok"] is True and r["summary"]["currency"] == "EUR"


def test_list_show_validate(ws, stored):
    assert go(ws, action="list")["invoices"][0]["slug"] == "1-09-2026"
    shown = go(ws, action="show", invoice="1-09-2026")
    assert shown["invoice"]["number"] == "1/09/2026" and shown["summary"]["buyer"].startswith("Klient")
    assert go(ws, action="validate") == {"ok": True, "errors": [], "warnings": []}
    assert go(ws, action="show", invoice="9/09/2026")["error"] == "no invoice '9/09/2026'"


def test_send_without_confirm_returns_the_plan_and_sends_nothing(ws, stored, http):
    r = go(ws, action="send", env="prod")
    assert r["ok"] is False and r["error"] == "not sent: confirmation missing or wrong"
    assert r["confirm"] == "1/09/2026" and "PRODUCTION" in r["summary"]
    wrong = go(ws, action="send", env="prod", confirm="yes")
    assert wrong["ok"] is False and wrong["confirm"] == "1/09/2026"
    assert http.requests == [] and stored.sent(Env.PROD) is None


def test_send_with_the_right_confirm(ws, stored, http, capsys):
    http.replies.extend(Response(s, b) for s, b in send())
    r = go(ws, action="send", env="prod", confirm="1/09/2026")
    assert r["ok"] is True and r["env"] == "prod" and r["sent"]["ksef_number"] == KSEF_NUMBER
    assert r["sent"]["sent_at"] == "2026-10-08T12:00:00Z"
    assert "logging in to KSeF prod" in capsys.readouterr().err, "progress goes to stderr"


def test_json_jobs_are_not_limited_to_the_environments_a_page_offers(ws, stored):
    ws.envs = (Env.PROD,)
    r = go(ws, action="send", env="test")
    assert r["confirm"] == "yes"


def test_compare_with_a_reference_file(ws, stored, tmp_path):
    ref = tmp_path / "ref.xml"
    ref.write_text(stored.xml())
    r = go(ws, action="compare", invoice="1/09/2026", reference=str(ref))
    assert (
        r["ok"] is True and r["consistent"] is True and r["missing"] == [] and "same structure" in r["report"]
    )
    r = go(ws, action="compare", reference=str(ref.with_name("nope.xml")))
    assert r["ok"] is False and "nope.xml" in r["error"]
