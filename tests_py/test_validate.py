from datetime import date

import pytest

from faktura import validate
from faktura.validate import Problems, SchemaError, check
from faktura.xml import fa3
from samples import TODAY, sample, sample_correction, sample_foreign


def test_corrections_need_a_reason_and_a_change():
    kor = sample_correction()
    p = check(kor, TODAY)
    assert p == Problems(), p.render()
    same = sample_correction()
    assert same.correction is not None
    same.lines = list(same.correction.before)
    same.correction.reason = " "
    e = "\n".join(check(same, TODAY).errors)
    assert "nothing changed" in e and "reason" in e
    cancel = sample_correction()
    cancel.lines.clear()
    assert check(cancel, TODAY).is_ok, "cancelling every line is allowed"


def test_the_sample_is_clean():
    p = check(sample(), TODAY)
    assert p == Problems(), p.render()


def test_catches_typos_before_ksef_does():
    inv = sample()
    inv.buyer.nip = "1111111112"
    inv.seller.bank_account = "61 1090"
    inv.issue_date = date(2026, 12, 1)
    inv.lines[0].name = "IT\x07"
    all_ = check(inv, TODAY).render()
    for expected in ["buyer NIP", "bank account", "in the future", "U+0007"]:
        assert expected in all_, f"missing '{expected}' in:\n{all_}"


def test_a_foreign_np_invoice_in_eur_is_clean():
    p = check(sample_foreign(), TODAY)
    assert p.is_ok, p.render()
    assert len(p.warnings) == 1, f"only the sale month differs: {p.render()}"


def test_foreign_buyer_and_currency_rules():
    inv = sample_foreign()
    inv.buyer.nip = "GB123"
    inv.exchange_rate = None
    inv.seller.swift = "bpko"
    all_ = check(inv, TODAY).render()
    for expected in ["into tax_id", "needs the NBP exchange rate", "SWIFT"]:
        assert expected in all_, f"missing '{expected}' in:\n{all_}"
    eu = sample_foreign()
    eu.buyer.country = "DE"
    eu.buyer.tax_id = "DE12345678901234"
    all_ = check(eu, TODAY).render()
    assert "EU VAT number" in all_ and "usually 'np II'" in all_, all_


def test_empty_invoice_is_an_error():
    inv = sample()
    inv.lines.clear()
    assert "no lines" in check(inv, TODAY).render()


def test_render_lists_errors_then_warnings():
    assert Problems(["a"], ["b"]).render() == "error: a\nwarning: b"
    assert Problems().is_ok


def test_xsd_reports_the_reason():
    broken = fa3(sample()).replace("<JST>2</JST>", "")
    with pytest.raises(SchemaError) as e:
        validate.xsd(broken)
    assert "GV" in str(e.value) and "not expected" in str(e.value)


def test_xsd_accepts_the_sample_and_rejects_garbage():
    validate.xsd(fa3(sample()))
    with pytest.raises(SchemaError):
        validate.xsd("<a>")
