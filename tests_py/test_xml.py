import copy
import os

import pytest

from faktura import validate
from faktura.model import Correction
from faktura.money import Quantity, Vat
from faktura.xml import fa3
from samples import FIXTURES, sample, sample_correction, sample_foreign


def golden(name: str, xml: str) -> None:
    """The exact bytes we send. Compare byte for byte, newlines included. `make golden` rewrites the files
    (`UPDATE_GOLDEN=1`) after an intended XML change: review the diff."""
    if os.environ.get("UPDATE_GOLDEN") == "1":
        (FIXTURES / name).write_bytes(xml.encode("utf-8"))
    expected = (FIXTURES / name).read_bytes()
    assert xml.encode("utf-8") == expected, f"{name} changed"


def test_golden_fa3():
    golden("golden-fa3.xml", fa3(sample()))


def test_golden_fa3_eur_np():
    """EUR, np I, a UK buyer with a foreign tax id, SWIFT and PKWiU."""
    golden("golden-fa3-eur-np.xml", fa3(sample_foreign()))


def test_golden_fa3_kor():
    """KOR: 1/09/2026 corrected from 168 to 160 hours."""
    golden("golden-fa3-kor.xml", fa3(sample_correction()))


def test_corrections_refer_to_the_original_and_state_the_difference():
    xml = fa3(sample_correction())
    for expected in [
        "<RodzajFaktury>KOR</RodzajFaktury>\n\t\t<PrzyczynaKorekty>Błędna liczba godzin</PrzyczynaKorekty>",
        "<NrKSeFFaKorygowanej>5265877635-20260930-0102030405A1-B2</NrKSeFFaKorygowanej>",
        "<P_13_1>-800.00</P_13_1>\n\t\t<P_14_1>-184.00</P_14_1>\n\t\t<P_15>-984.00</P_15>",
        "<P_8B>168</P_8B>",
        "<StanPrzed>1</StanPrzed>",
        "<P_8B>160</P_8B>",
    ]:
        assert expected in xml
    assert xml.count("<StanPrzed>") == 1, "only the original row"
    assert "<Platnosc>" not in xml, "a refund has no payment terms"
    assert "Podmiot2K" not in xml

    up = sample_correction()
    up.lines[0].quantity = Quantity.parse("170")
    up.buyer.address_line1 = "ul. Nowa 2"
    assert up.correction is not None
    up.correction.buyer_before = sample().buyer
    xml = fa3(up)
    assert "<P_15>246.00</P_15>" in xml and "<Platnosc>" in xml
    assert "<Podmiot2K>\n\t\t\t<DaneIdentyfikacyjne>\n\t\t\t\t<NIP>1111111111</NIP>" in xml


def test_escapes_and_collapses_text():
    xml = fa3(sample())
    assert "<Nazwa>Klient Sp. z o.o. &amp; Co</Nazwa>" in xml
    assert "<NrRB>61109010140000071219812874</NrRB>" in xml
    assert "<P_13_1>16800.00</P_13_1>" in xml
    assert "<P_14_1>3864.00</P_14_1>" in xml
    assert "<P_15>20664.00</P_15>" in xml
    assert "<DataWytworzeniaFa>2026-09-30T10:00:00Z</DataWytworzeniaFa>" in xml
    spaced = sample()
    spaced.lines[0].name = "  Usługi \n  <IT>  "
    assert "<P_7>Usługi &lt;IT&gt;</P_7>" in fa3(spaced)


def test_foreign_buyers_are_identified_by_country():
    uk = fa3(sample_foreign())
    for expected in [
        "<KodKraju>GB</KodKraju>\n\t\t\t<NrID>123456789</NrID>",
        "<KodWaluty>EUR</KodWaluty>",
        "<P_13_8>3905.00</P_13_8>",
        "<P_12>np I</P_12>",
        "<PKWiU>62.10.B</PKWiU>",
        "<KursWaluty>4.3128</KursWaluty>",
        "<NrRB>PL61109010140000071219812874</NrRB>",
        "<SWIFT>WBKPPLPP</SWIFT>",
    ]:
        assert expected in uk
    assert "P_14_" not in uk and "<NIP>GB" not in uk

    eu = sample_foreign()
    eu.buyer.country = "DE"
    eu.buyer.tax_id = "DE123456789"
    eu.lines[0].vat = Vat.NP_II
    xml = fa3(eu)
    assert "<KodUE>DE</KodUE>\n\t\t\t<NrVatUE>123456789</NrVatUE>" in xml
    assert "<P_13_9>3905.00</P_13_9>" in xml


def test_taxed_lines_in_a_foreign_currency_state_vat_in_pln():
    inv = sample_foreign()
    inv.lines[0].vat = Vat.R23
    xml = fa3(inv)
    # 3905.00 EUR * 23% = 898.15 EUR; * 4.3128 = 3873.54 PLN
    assert "<P_14_1>898.15</P_14_1>\n\t\t<P_14_1W>3873.54</P_14_1W>" in xml


def _schema_cases():
    eu = sample_foreign()
    eu.buyer.country = "DE"
    eu.buyer.tax_id = "DE123456789"
    no_id = sample_foreign()
    no_id.buyer.tax_id = None
    taxed = sample_foreign()
    taxed.lines[0].vat = Vat.R23
    kor_up = sample_correction()
    kor_up.lines[0].quantity = Quantity.parse("170")
    assert kor_up.correction is not None
    kor_up.correction.buyer_before = sample().buyer
    kor_eur = sample_foreign()
    kor_eur.number = "KOR/1/08/2026"
    kor_eur.lines[0].quantity = Quantity.parse("150")
    kor_eur.correction = Correction(
        **{**sample_correction().correction.model_dump(), "before": sample_foreign().lines}  # type: ignore[union-attr]
    )
    kor_cancel = sample_correction()
    kor_cancel.lines.clear()
    return {
        "PL": sample(),
        "UK np I EUR": sample_foreign(),
        "EU": eu,
        "no id": no_id,
        "EUR 23%": taxed,
        "KOR down": sample_correction(),
        "KOR up + buyer": kor_up,
        "KOR EUR": kor_eur,
        "KOR to zero": kor_cancel,
    }


@pytest.mark.parametrize("name", list(_schema_cases()))
def test_passes_the_official_schema(name):
    validate.xsd(fa3(_schema_cases()[name]))


def test_fa3_does_not_mutate_its_input():
    inv = sample_correction()
    before = copy.deepcopy(inv)
    fa3(inv)
    assert inv == before
