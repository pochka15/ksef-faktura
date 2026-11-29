from datetime import UTC, date, datetime

import pytest

from faktura import inspect, pdf, validate
from faktura.env import Env
from faktura.money import Vat
from faktura.xml import fa3
from ksef_api import Response, Sent
from ksef_script import KSEF_NUMBER, fetch, send
from samples import TODAY, line, sample, sample_foreign
from workspace import ops
from workspace.build import GenerateJob, build
from workspace.store import read


def script(http, replies):
    http.replies.extend(Response(s, b) for s, b in replies)


def test_the_send_plan_needs_the_invoice_number_on_prod(ws, stored):
    prod = ops.plan_send(ws, stored, Env.PROD)
    assert prod.confirmation == "1/09/2026"
    assert "PRODUCTION" in prod.summary
    assert "Send to KSeF PROD (https://api.ksef.mf.gov.pl/v2) as NIP 5265877635" in prod.summary
    test = ops.plan_send(ws, stored, Env.TEST)
    assert test.confirmation == "yes" and "fake data" in test.summary
    assert ops.plan_send(ws, stored, Env.DEMO).confirmation == "yes"


@pytest.mark.parametrize("confirm", [None, "", "yes", "1-09-2026", "2/09/2026"])
def test_a_wrong_confirmation_sends_nothing(ws, stored, http, confirm):
    with pytest.raises(ops.NotConfirmed) as e:
        ops.send_confirmed(ws, stored, Env.PROD, confirm, print)
    assert e.value.plan.confirmation == "1/09/2026"
    assert str(e.value) == "not sent: type '1/09/2026' to confirm"
    assert http.requests == []
    assert stored.sent(Env.PROD) is None


def test_the_exact_confirmation_sends_and_records(ws, stored, http, tmp_path):
    script(http, send(upo="<UPO>receipt</UPO>"))
    log: list[str] = []
    record = ops.send_confirmed(ws, stored, Env.PROD, " 1/09/2026 ", log.append)
    assert record.ksef_number == KSEF_NUMBER
    assert record.sent_number == "1/09/2026" and record.sent_at == ws.clock()
    assert stored.sent(Env.PROD) == record
    assert (stored.dir / "upo-prod.xml").read_text() == "<UPO>receipt</UPO>"
    assert http.paths()[-1] == "DELETE /auth/sessions/current"
    assert http.requests[0].url.startswith("https://api.ksef.mf.gov.pl/v2/")
    assert log[0] == "logging in to KSeF prod as 5265877635..." and log[-1].startswith("PDF updated")
    # The PDF now carries the KSeF number: it is re-rendered, not the plain one.
    assert (tmp_path / "out" / "Faktura 1-09-2026.pdf").read_bytes() != pdf.render(stored.invoice)
    with pytest.raises(ValueError, match=r"already sent to KSeF prod as .* on 2026-10-08T12:00:00Z"):
        ops.plan_send(ws, stored, Env.PROD)


def test_a_test_send_goes_to_the_test_api_with_the_test_token_and_can_repeat(ws, stored, http):
    script(http, send())
    ops.send(ws, stored, Env.TEST, print)
    assert http.requests[0].url.startswith("https://api-test.ksef.mf.gov.pl/v2/")
    assert stored.sent(Env.TEST) is not None
    assert ops.plan_send(ws, stored, Env.TEST).confirmation == "yes"


def test_a_missing_token_stops_before_any_request(ws, stored, http, tokens):
    del tokens.tokens["prod"]
    with pytest.raises(ValueError, match="no KSeF prod token"):
        ops.send(ws, stored, Env.PROD, print)
    assert http.requests == []


def test_a_rejected_login_still_ends_without_a_record(ws, stored, http):
    script(http, [(500, "boom")])
    with pytest.raises(ValueError):
        ops.send(ws, stored, Env.PROD, print)
    assert stored.sent(Env.PROD) is None


def test_an_invalid_invoice_is_not_planned(ws, stored):
    xml_path = stored.xml_path
    xml_path.write_text("<Faktura/>")
    assert "FA(3) schema" in " ".join(ops.validate_stored(ws, stored).errors)
    with pytest.raises(ValueError, match="not sending, fix these first"):
        ops.plan_send(ws, stored, Env.PROD)


def correction_job(reason: str) -> GenerateJob:
    return GenerateJob(
        corrects="1/09/2026",
        reason=reason,
        issue_date=date(2026, 10, 8),
        lines=[line("Usługi IT", "160", "100", Vat.R23)],
    )


def record(ws, number: str, env: Env, ksef_number: str, sent_number: str) -> None:
    sent = Sent(ksef_number=ksef_number, session_reference="S", invoice_reference="I")
    ws.record_sent(ws.find(number), env, sent, sent_number, ws.clock())


def test_corrections_refer_to_the_original_in_each_environment(ws, stored):
    with pytest.raises(ValueError, match="not in KSeF yet"):
        build(ws, correction_job("x"))

    test_k = "5265877635-20261008-0102030405A1-B2"
    prod_k = "5265877635-20260930-0102030405A1-C3"
    record(ws, "1/09/2026", Env.TEST, test_k, "1/09/2026-T99")
    inv = build(ws, correction_job("Błędna liczba godzin")).invoice
    assert inv.number == "KOR/1/09/2026"
    assert inv.sale_date == sample().sale_date, "the original's sale date"
    assert inv.buyer == sample().buyer, "the original's buyer, not the config's"
    c = inv.correction
    assert c is not None and (c.original.ksef_number, c.before) == (test_k, sample().lines)
    assert c.buyer_before is None
    kor = ops.generate(ws, inv).stored

    xml, number = ops.xml_for(ws, kor, Env.TEST)
    assert number.startswith("KOR/1/09/2026-T")
    assert "<NrFaKorygowanej>1/09/2026-T99</NrFaKorygowanej>" in xml
    assert f"<NrKSeFFaKorygowanej>{test_k}<" in xml
    assert "refunds 984,00 PLN" in ops.plan_send(ws, kor, Env.TEST).summary
    with pytest.raises(ValueError, match="not in KSeF demo"):
        ops.xml_for(ws, kor, Env.DEMO)

    # The original reaches prod: the correction must be saved again to carry the prod number.
    record(ws, "1/09/2026", Env.PROD, prod_k, "1/09/2026")
    with pytest.raises(ValueError, match="Edit and Save"):
        ops.xml_for(ws, kor, Env.PROD)
    kor = ops.generate(ws, build(ws, correction_job("Błędna liczba godzin")).invoice).stored
    assert ops.xml_for(ws, kor, Env.PROD) == (kor.xml(), "KOR/1/09/2026")
    assert prod_k in kor.xml()

    again = correction_job("again")
    again.number = "KOR2/1/09/2026"
    with pytest.raises(ValueError, match="already corrected by KOR/1/09/2026"):
        build(ws, again)
    with pytest.raises(ValueError, match="itself a correction"):
        ops.original(ws, "KOR/1/09/2026")


def test_a_correction_needs_matching_currency_and_a_reason_only_with_corrects(ws, stored):
    record(ws, "1/09/2026", Env.PROD, KSEF_NUMBER, "1/09/2026")
    job = correction_job("x")
    job.currency = "EUR"
    with pytest.raises(ValueError, match="keeps the currency of 1/09/2026 \\(PLN\\)"):
        build(ws, job)
    with pytest.raises(ValueError, match="'reason' is for corrections"):
        build(ws, GenerateJob(reason="x"))


def test_fake_copies_keep_the_shape_but_not_the_people():
    at = datetime(2026, 10, 8, 12, tzinfo=UTC)
    copy = ops.fake_copy(sample(), "5265877635", at)
    assert copy.number == f"1/09/2026-T{int(at.timestamp())}"
    assert copy.seller.nip == "5265877635" and "Klient" not in copy.buyer.name
    assert copy.lines == sample().lines
    c = inspect.compare(fa3(copy), fa3(sample()))
    assert not c.missing and not c.extra, c.render()
    assert validate.check(copy, TODAY).is_ok


def test_fake_copies_of_foreign_invoices_stay_foreign():
    original = sample_foreign()
    copy = ops.fake_copy(original, "5265877635", datetime(2026, 10, 8, 12, tzinfo=UTC))
    assert copy.buyer.country == "GB" and copy.buyer.tax_id == "GB123456789"
    assert copy.seller.bank_account.startswith("PL") and copy.currency == "EUR"
    c = inspect.compare(fa3(copy), fa3(original))
    assert not c.missing and not c.extra, c.render()


def test_fetch_downloads_each_invoice_once_and_lists_them(ws, stored, http):
    xml = stored.xml()
    script(http, [*fetch(KSEF_NUMBER), (200, xml), (204, "")])
    found = ops.fetch(ws, Env.PROD, days=30)
    assert [m.ksef_number for m, _ in found] == [KSEF_NUMBER]
    path = ws.fetched_dir(Env.PROD) / f"{KSEF_NUMBER}.xml"
    assert read(path) == xml
    body = http.requests[5].json
    assert (
        body["dateRange"]["from"] == "2026-09-08T12:00:00Z"
        and body["dateRange"]["to"] == "2026-10-08T12:00:00Z"
    )
    [view] = ops.fetched(ws)
    assert (view.env, view.ksef_number, view.number, view.issue_date) == (
        "prod",
        KSEF_NUMBER,
        "1/09/2026",
        "2026-09-30",
    )

    script(http, [*fetch(KSEF_NUMBER), (204, "")])  # already there: not downloaded again
    count = len(http.requests)
    ops.fetch(ws, Env.PROD)
    assert not any("/invoices/ksef/" in r.url for r in http.requests[count:])

    label, ref, comparison = ops.compare(ws, None, None)
    assert (label, ref) == ("1/09/2026", str(path)) and comparison.is_consistent


def test_compare_without_anything_fetched_says_what_to_do(ws, stored):
    with pytest.raises(ValueError, match="nothing fetched yet"):
        ops.compare(ws, None, None)


def test_fetched_paths_cannot_leave_the_folder(ws, stored):
    for bad in ("../../config", "", "a/b", "x.y"):
        with pytest.raises(ValueError, match="not a KSeF number"):
            ws.fetched_path(Env.PROD, bad)
    with pytest.raises(ValueError, match="has not been fetched from KSeF prod"):
        ws.fetched_path(Env.PROD, "nope")


def test_env_restriction(ws):
    ws.envs = (Env.PROD,)
    assert ws.require_env(Env.PROD) == Env.PROD
    with pytest.raises(ValueError, match="KSeF test is off: start with `ksef --test-envs`"):
        ws.require_env(Env.TEST)


def test_today_can_be_a_function(ws):
    ws._today = lambda: date(2027, 1, 2)
    assert ws.today == date(2027, 1, 2)


def test_an_unconfirmed_prod_send_is_checked_not_uploaded_again(ws, stored, http):
    script(
        http,
        [
            *send()[:8],  # login, key, open session, upload
            *[(200, '{"status":{"code":150}}')] * 90,
            (204, ""),  # close
            (204, ""),  # logout
        ],
    )
    with pytest.raises(ValueError, match="may already be in KSeF prod"):
        ops.send_confirmed(ws, stored, Env.PROD, "1/09/2026", print)
    assert stored.sent(Env.PROD) is None and stored.pending(Env.PROD) is not None
    with pytest.raises(ValueError, match="uploaded to KSeF prod without a confirmation"):
        ops.generate(ws, sample())
    plan = ops.plan_send(ws, stored, Env.PROD)
    assert "uploads nothing" in plan.summary and plan.confirmation == "1/09/2026"

    http.requests.clear()
    script(
        http,
        [
            *send()[:5],  # login
            (200, f'{{"status":{{"code":200}},"ksefNumber":"{KSEF_NUMBER}"}}'),
            (200, "<UPO/>"),
            (204, ""),
        ],
    )
    record = ops.send_confirmed(ws, stored, Env.PROD, "1/09/2026", print)
    assert record.ksef_number == KSEF_NUMBER and stored.pending(Env.PROD) is None
    assert not any("/invoices" in p and p.startswith("POST") for p in http.paths()), "nothing uploaded"


def test_a_rejected_check_of_an_earlier_upload_clears_it(ws, stored, http):
    ws.record_pending(stored, Env.PROD, "S1", "I1", "1/09/2026")
    script(http, [*send()[:5], (200, '{"status":{"code":450,"description":"Błąd"}}'), (204, "")])
    with pytest.raises(ValueError, match="rejected"):
        ops.send_confirmed(ws, stored, Env.PROD, "1/09/2026", print)
    assert stored.pending(Env.PROD) is None and stored.sent(Env.PROD) is None
