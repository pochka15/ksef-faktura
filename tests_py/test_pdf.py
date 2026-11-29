import os
from pathlib import Path

import pytest

from faktura import pdf
from faktura.i18n import Lang
from faktura.money import Vat
from samples import line, sample, sample_correction, sample_foreign


def preview(name: str, data: bytes) -> None:
    """`KSEF_PDF_PREVIEW=<dir>` writes the sample PDFs for eyeballing."""
    if directory := os.environ.get("KSEF_PDF_PREVIEW"):
        (Path(directory) / f"sample-{name}.pdf").write_bytes(data)


@pytest.mark.parametrize("lang", [Lang.PL, Lang.EN])
def test_renders_both_languages(lang):
    inv = sample()
    inv.language = lang
    data = pdf.render(inv, "5265877635-20260930-0102030405A1-B2")
    assert data.startswith(b"%PDF"), lang
    preview(lang.code, data)


def test_corrections_print_before_after_and_the_refund():
    up = sample_correction()
    up.lines.append(line("Licencja", "1", "500", Vat.R8))
    up.buyer.address_line1 = "ul. Nowa 2"
    assert up.correction is not None
    up.correction.buyer_before = sample().buyer
    cancel = sample_correction()
    cancel.lines.clear()
    for name, inv in [("kor", sample_correction()), ("kor-up", up), ("kor-cancel", cancel)]:
        preview(name, pdf.render(inv))
    d = pdf.data(sample_correction())
    assert d["refund"] is True
    assert d["to_pay"] == "984,00 PLN"
    assert d["total"]["gross"] == "-984,00"
    assert d["in_words"] == "dziewięćset osiemdziesiąt cztery PLN 00/100"
    assert d["correction"]["before"]["lines"][0]["qty"] == "168"
    assert d["correction"]["after"]["total"]["gross"] == "19 680,00"


def test_foreign_invoices_show_currency_rate_and_countries():
    inv = sample_foreign()
    data = pdf.render(inv)
    assert data.startswith(b"%PDF")
    preview("eur", data)
    d = pdf.data(inv)
    assert d["to_pay"] == "3 905,00 EUR"
    assert d["in_words"] == "trzy tysiące dziewięćset pięć EUR zero centów"
    assert d["lines"][0]["vat_rate"] == "np"
    assert d["lines"][0]["qty"] == "156,2"
    assert d["lines"][0]["name"].endswith("(PKWiU 62.10.B)")
    assert d["rates"][0]["rate"] == "np"
    assert d["account"] == "PL61 1090 1014 0000 0712 1981 2874"
    assert (d["swift"], d["account_currency"]) == ("WBKPPLPP", "EUR")
    assert d["buyer"]["address"] == "1 Example Street, EC1A 1AA London, Wielka Brytania"
    assert d["seller"]["address"] == "ul. Testowa 1, 00-001 Warszawa, Polska"
    assert (d["buyer"]["id_label"], d["buyer"]["nip"]) == ("tax_id", "GB123456789")
    assert d["fx"][0] == (
        "Kurs waluty PLN/EUR 4,3128, tabela kursów średnich NBP nr 147/A/NBP/2026 / z dnia 2026-07-31"
    )
    assert d["fx"][1] == "Przeliczona kwota VAT: 0,00 PLN"
    domestic = pdf.data(sample())
    assert domestic["fx"] is None
    assert domestic["buyer"]["address"] == "ul. Testowa 1, 00-001 Warszawa", "no country for PL-only"


def test_template_data_is_formatted_for_the_reader():
    d = pdf.data(sample())
    assert d["total"]["gross"] == "20 664,00"
    assert d["to_pay"] == "20 664,00 PLN"
    assert d["account"] == "61 1090 1014 0000 0712 1981 2874"
    assert d["lines"][0]["vat_rate"] == "23%"
    assert d["ksef_number"] is None
    assert d["in_words"].startswith("dwadzieścia tysięcy")


def test_file_stem_follows_the_language():
    inv = sample()
    assert pdf.file_stem(inv) == "Faktura 1-09-2026"
    inv.language = Lang.EN
    assert pdf.file_stem(inv) == "Invoice 1-09-2026"


def test_labels_and_language_parsing():
    assert Lang("EN") == Lang.EN
    assert Lang.PL.labels()["title"] == "Faktura"
    assert Lang.EN.labels()["buyer"] == "Buyer"
    assert len(Lang.PL.labels()) == len(Lang.EN.labels()) == 46


def test_output_is_reproducible():
    assert pdf.render(sample()) == pdf.render(sample())
