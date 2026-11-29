import json

import django
import pytest

from faktura.env import Env
from faktura.money import Vat
from ksef_api import Response, Sent
from ksef_script import KSEF_NUMBER, fetch, send
from samples import line
from workspace import Workspace, ops
from workspace.build import GenerateJob, build

django.setup()

from django.test import Client  # noqa: E402

from server import context, wire  # noqa: E402

LINE = {"name": "Usługi IT", "quantity": "168", "unit": "godz.", "net_price": "100,00", "vat": "23"}
FORM = {"issue_date": "2026-09-30", "lines": [LINE, {}]}


@pytest.fixture
def client(ws, monkeypatch) -> Client:
    monkeypatch.setattr(context, "factory", lambda: ws)
    return Client(HTTP_HOST="localhost")


def post(client, path, body):
    return client.post(path, json.dumps(body), content_type="application/json")


def test_state_lists_buyers_invoices_and_tokens(client, ws, stored):
    st = client.get("/api/state").json()
    assert st["seller"] == {"name": "Jan Kowalski", "nip": "5265877635"}
    assert [b["key"] for b in st["buyers"]] == ["client", "uk"]
    assert st["buyers"][1] == {
        "key": "uk",
        "name": "Example Studio Ltd",
        "nip": "GB123456789",
        "currency": "EUR",
    }
    assert st["default_buyer"] == "client" and st["today"] == "2026-10-08"
    assert st["envs"] == ["test", "demo", "prod"] and st["tokens"] == {
        "test": True,
        "demo": False,
        "prod": True,
    }
    assert st["invoices"][0]["slug"] == "1-09-2026" and st["invoices"][0]["gross_text"] == "20\xa0664,00"
    assert st["config_problems"] == [] and st["fetched"] == []


def test_only_the_offered_environments_are_listed_and_checked(client, ws):
    ws.envs = (Env.PROD,)
    st = client.get("/api/state").json()
    assert st["envs"] == ["prod"] and st["tokens"] == {"prod": True}


def test_the_draft_fills_defaults_and_formats_totals(client):
    d = post(client, "/api/draft", {"form": FORM}).json()
    assert d["invoice"]["number"] == "1/09/2026" and d["invoice"]["due_date"] == "2026-10-07"
    assert len(d["invoice"]["lines"]) == 1, "blank row skipped"
    assert d["totals"]["gross"] == "20\xa0664,00" and d["totals"]["currency"] == "PLN"
    assert d["totals"]["in_words"].startswith("dwadzieścia tysięcy") and d["totals"]["refund"] is False
    assert d["rows"] == ["16\xa0800,00", None]
    assert d["errors"] == [] and d["pdf_name"] == "Faktura 1-09-2026.pdf"
    assert d["exists"] is False and d["last"] is None


def test_bad_lines_are_reported_by_row_without_breaking_the_preview(client):
    form = {**FORM, "lines": [*FORM["lines"], {**LINE, "name": "Licencja", "quantity": "x"}]}
    d = post(client, "/api/draft", {"form": form}).json()
    assert len(d["invoice"]["lines"]) == 1 and d["rows"][2] is None
    assert d["errors"][0].startswith("line 3: quantity")
    r = post(client, "/api/save", {"form": form})
    assert r.status_code == 400 and "line 3" in r.json()["error"]


def test_save_then_view_and_pdfs(client, ws, tmp_path, opened):
    saved = post(client, "/api/save", {"form": FORM}).json()
    assert saved["invoice"]["number"] == "1/09/2026" and saved["pdf"] == str(
        tmp_path / "out" / "Faktura 1-09-2026.pdf"
    )
    draft_pdf = post(client, "/api/draft/pdf", {"form": FORM})
    assert draft_pdf.status_code == 200 and draft_pdf["Content-Type"] == "application/pdf"
    assert draft_pdf.content.startswith(b"%PDF")

    one = client.get("/api/invoice", {"number": "1/09/2026"}).json()
    assert one["errors"] == [] and one["locked"] is False and one["sent"] == {}
    assert one["lines"][0]["net"] == "16\xa0800,00" and one["cannot_correct"].endswith(
        "is not in KSeF yet: edit it instead of correcting it"
    )
    pdf = client.get("/api/invoice/pdf", {"number": "1-09-2026"})
    assert pdf["Content-Type"] == "application/pdf" and pdf.content.startswith(b"%PDF")

    (tmp_path / "out" / "Faktura 1-09-2026.pdf").unlink()
    open_reply = post(client, "/api/open", {"number": "1/09/2026"}).json()
    assert opened == [tmp_path / "out" / "Faktura 1-09-2026.pdf"] and open_reply["pdf"] == str(opened[0])
    assert opened[0].exists(), "written again when it was moved away"


def test_saving_over_another_invoice_needs_the_edit_flow(client):
    post(client, "/api/save", {"form": FORM})
    again = post(client, "/api/save", {"form": {**FORM, "number": "1/09/2026"}})
    assert again.status_code == 400 and "already exists" in again.json()["error"]
    edit = post(client, "/api/save", {"form": {**FORM, "number": "1/09/2026", "replaces": "1/09/2026"}})
    assert edit.status_code == 200
    d = post(client, "/api/draft", {"form": FORM}).json()
    assert d["invoice"]["number"] == "2/09/2026", "next free number"
    assert d["last"]["number"] == "1/09/2026" and d["last"]["lines"][0]["name"] == "Usługi IT"


def test_plan_and_the_wrong_confirmation(client, stored, http):
    p = client.get("/api/plan", {"number": "1/09/2026", "env": "prod"}).json()
    assert p["confirm"] == "1/09/2026" and "PRODUCTION" in p["summary"]
    bad = post(client, "/api/send", {"number": "1/09/2026", "env": "prod", "confirm": "yes"})
    assert bad.status_code == 400 and bad.json() == {"error": "not sent: type '1/09/2026' to confirm"}
    assert http.requests == [] and stored.sent(Env.PROD) is None


def test_send_with_the_exact_confirmation(client, ws, stored, http):
    http.replies.extend(Response(s, b) for s, b in send())
    r = post(client, "/api/send", {"number": "1/09/2026", "env": "prod", "confirm": "1/09/2026"})
    assert r.status_code == 200
    body = r.json()
    assert body["sent"]["ksef_number"] == KSEF_NUMBER and body["log"][0].startswith("logging in to KSeF prod")
    one = client.get("/api/invoice", {"number": "1/09/2026"}).json()
    assert one["locked"] is True and one["sent"]["prod"]["ksef_number"] == KSEF_NUMBER
    assert one["summary"]["sent"] == {"prod": KSEF_NUMBER}
    assert one["cannot_correct"] is None


def test_a_send_that_fails_halfway_shows_the_progress_and_the_error(client, stored, http):
    http.replies.append(Response(500, "boom"))
    r = post(client, "/api/send", {"number": "1/09/2026", "env": "prod", "confirm": "1/09/2026"})
    assert r.status_code == 400
    assert r.json()["error"].startswith("logging in to KSeF prod as 5265877635...\n")


def test_disabled_environments_are_refused_everywhere(client, ws, stored):
    ws.envs = (Env.PROD,)
    calls = [
        client.get("/api/plan", {"number": "1/09/2026", "env": "test"}),
        post(client, "/api/send", {"number": "1/09/2026", "env": "test", "confirm": "yes"}),
        post(client, "/api/fetch", {"env": "demo"}),
        client.get("/api/compare", {"number": "1/09/2026", "env": "test", "ksef_number": "X"}),
    ]
    for r in calls:
        assert r.status_code == 400 and "--test-envs" in r.json()["error"]
    assert client.get("/api/plan", {"number": "1/09/2026", "env": "prod"}).status_code == 200


def test_fetch_and_compare_only_fetched_files(client, stored, http):
    script = [*fetch(KSEF_NUMBER), (200, stored.xml()), (204, "")]
    http.replies.extend(Response(s, b) for s, b in script)
    r = post(client, "/api/fetch", {"env": "prod", "days": 30}).json()
    assert r["count"] == 1 and r["fetched"][0]["number"] == "1/09/2026"
    ok = client.get("/api/compare", {"number": "1/09/2026", "env": "prod", "ksef_number": KSEF_NUMBER}).json()
    assert ok["consistent"] is True and ok["ours"] == "1/09/2026" and ok["different"] == []
    for bad in ("../../config", "nope"):
        r = client.get("/api/compare", {"number": "1/09/2026", "env": "prod", "ksef_number": bad})
        assert r.status_code == 400
    assert (
        "not a KSeF number"
        in client.get("/api/compare", {"number": "1/09/2026", "env": "prod", "ksef_number": "../x"}).json()[
            "error"
        ]
    )
    st = client.get("/api/state").json()
    assert st["fetched"][0]["env"] == "prod" and st["fetched"][0]["ksef_number"] == KSEF_NUMBER


def test_nbp_goes_through_the_injected_transport(client, http):
    nbp = {
        "table": "A",
        "currency": "euro",
        "code": "EUR",
        "rates": [{"no": "147/A/NBP/2026", "effectiveDate": "2026-07-31", "mid": 4.3128}],
    }
    http.replies.append(Response(200, json.dumps(nbp)))
    r = post(client, "/api/nbp", {"currency": "EUR", "sale_date": "2026-08-03"}).json()
    assert r == {"rate": "4,3128", "table": "147/A/NBP/2026", "date": "2026-07-31"}


def test_mistakes_come_back_as_400_with_a_message(client, stored):
    assert client.get("/api/invoice", {"number": "9/09/2026"}).json() == {"error": "no invoice '9/09/2026'"}
    assert client.get("/api/invoice").json() == {"error": "number: Field required"}
    assert client.get("/api/plan", {"number": "1/09/2026", "env": "mars"}).status_code == 400
    assert post(client, "/api/open", {"nummber": "x"}).status_code == 400  # unknown field
    assert client.post("/api/save", "not json", content_type="application/json").status_code == 400
    wrong_type = client.post("/api/save", "{}", content_type="text/plain")
    assert wrong_type.status_code == 415 and "error" in wrong_type.json()
    eur = post(client, "/api/draft", {"form": {"currency": "EUR", "lines": [LINE]}})
    assert eur.status_code == 200 and "needs the NBP exchange rate" in eur.json()["errors"][0]
    bad_date = post(client, "/api/draft", {"form": {"issue_date": "nope"}})
    assert bad_date.status_code == 400 and bad_date.json()["error"].startswith("form.issue_date")
    assert client.get("/api/state", {"x": "1"}).status_code == 400
    assert client.get("/api/nope").status_code == 404


def test_a_broken_config_is_a_400_not_a_crash(client, home):
    (home / "config.json").write_text("{ nope")
    r = client.get("/api/state")
    assert r.status_code == 400 and r.json()["error"].startswith("config.json:")


def test_foreign_origin_is_refused(client):
    assert client.get("/api/state", headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/state", headers={"Origin": "http://localhost:4182"}).status_code == 403, (
        "another page on localhost is still another origin"
    )
    post_ = client.post(
        "/api/save",
        "{}",
        content_type="application/json",
        headers={"Origin": "http://localhost.evil.example"},
    )
    assert post_.status_code == 403


def test_foreign_host_is_refused(client):
    assert client.get("/api/state", HTTP_HOST="evil.example").status_code == 400
    assert client.get("/api/state", HTTP_HOST="127.0.0.1:4851").status_code == 200


def test_the_default_factory_builds_a_workspace_for_the_enabled_envs(monkeypatch):
    monkeypatch.undo()  # the real factory, on this test's KSEF_HOME
    built = context._default()
    assert isinstance(built, Workspace) and built.envs == (Env.PROD,)


def test_the_wire_models_cover_what_the_routes_use():
    assert wire.PlanQuery.model_fields["env"].annotation == wire.EnvName


def test_everything_a_stored_invoice_shows_is_derived_on_the_server(client, ws, stored):
    ws.record_sent(
        stored,
        Env.TEST,
        Sent(ksef_number=KSEF_NUMBER, session_reference="S", invoice_reference="I"),
        "1/09/2026-T1",
        ws.clock(),
    )
    job = GenerateJob(corrects="1/09/2026", reason="x", lines=[line("Usługi IT", "160", "100", Vat.R23)])
    ops.generate(ws, build(ws, job).invoice)
    kor = client.get("/api/invoice", {"number": "KOR/1/09/2026"}).json()
    assert kor["correction"]["reason"] == "x" and kor["correction"]["original_slug"] == "1-09-2026"
    assert kor["totals"]["refund"] is True and kor["totals"]["due"] == "984,00"
    assert (
        kor["correction"]["before_gross"] == "20\xa0664,00"
        and kor["correction"]["after_gross"] == "19\xa0680,00"
    )
    orig = client.get("/api/invoice", {"number": "1/09/2026"}).json()
    assert orig["corrections"] == [{"number": "KOR/1/09/2026", "slug": "KOR-1-09-2026"}]
    assert orig["cannot_correct"] == "already corrected by KOR/1/09/2026"


def test_only_the_page_itself_may_call_the_api(client, monkeypatch):
    monkeypatch.delenv("KSEF_WEB_ORIGIN", raising=False)
    assert client.get("/api/state", HTTP_ORIGIN="http://localhost").status_code == 200
    assert client.get("/api/state").status_code == 200, "no Origin: not a cross-site browser request"
    for other in ("http://localhost:3000", "http://127.0.0.1:4849", "https://evil.example"):
        r = client.post(
            "/api/send",
            json.dumps({"number": "1/09/2026", "env": "prod", "confirm": "1/09/2026"}),
            content_type="application/json",
            HTTP_ORIGIN=other,
        )
        assert r.status_code == 403, other
    monkeypatch.setenv("KSEF_WEB_ORIGIN", "http://localhost:4849")
    for dev in ("http://localhost:4849", "http://127.0.0.1:4849"):
        assert client.get("/api/state", HTTP_ORIGIN=dev).status_code == 200


def test_editing_keeps_the_saved_buyer_unless_another_is_picked(client, ws):
    saved = post(client, "/api/save", {"form": {**FORM, "buyer": "uk", "currency": "EUR"} | _eur()}).json()
    assert saved["invoice"]["buyer"] == "Example Studio Ltd"
    # The buyer left config (or never matched it): an edit must not fall back to the default buyer.
    config = ws.config()
    del config.buyers["uk"]
    ws.save_config(config)
    edit = {**FORM, "number": "1/09/2026", "replaces": "1/09/2026", "currency": "EUR"} | _eur()
    assert (
        post(client, "/api/draft", {"form": edit}).json()["invoice"]["buyer"]["name"] == "Example Studio Ltd"
    )
    post(client, "/api/save", {"form": edit})
    assert ws.find("1/09/2026").invoice.buyer.tax_id == "GB123456789"
    picked = post(client, "/api/draft", {"form": {**edit, "buyer": "client"}}).json()
    assert picked["invoice"]["buyer"]["name"] == "Klient Sp. z o.o."


def _eur() -> dict:
    return {"exchange_rate": {"rate": "4,25", "table": "190/A/NBP/2026", "date": "2026-09-29"}}
