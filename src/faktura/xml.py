"""The FA(3) e-invoice XML that KSeF accepts. Element order follows `assets/xsd/FA3.xsd`; when KSeF bumps
the schema, this file and the XSD are the two things to update."""

from __future__ import annotations

from datetime import UTC

from faktura import ids
from faktura.model import Invoice, Line, Party
from faktura.money import Rate

NAMESPACE = "http://crd.gov.pl/wzor/2025/06/25/13775/"
SYSTEM_CODE = "FA (3)"
SCHEMA_VERSION = "1-0E"
FORM_VALUE = "FA"
SYSTEM_INFO = "ksef-cli 0.1.0"
PAYMENT_TRANSFER = "6"  # `FormaPlatnosci` 6 = przelew (bank transfer)


def fa3(inv: Invoice, system_info: str = SYSTEM_INFO) -> str:
    x = _Xml()
    x.raw('<?xml version="1.0" encoding="UTF-8"?>')
    x.raw(
        '<Faktura xmlns:etd="http://crd.gov.pl/xml/schematy/dziedzinowe/mf/2022/01/05/eD/DefinicjeTypy/" '
        f'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns="{NAMESPACE}">'
    )

    x.open("Naglowek")
    x.raw(
        f'<KodFormularza kodSystemowy="{SYSTEM_CODE}" wersjaSchemy="{SCHEMA_VERSION}">{FORM_VALUE}</KodFormularza>'
    )
    x.leaf("WariantFormularza", "3")
    x.leaf("DataWytworzeniaFa", inv.created_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
    x.leaf("SystemInfo", system_info)
    x.close("Naglowek")

    x.open("Podmiot1")
    _party(x, inv.seller, buyer=False)
    x.close("Podmiot1")

    x.open("Podmiot2")
    _party(x, inv.buyer, buyer=True)
    # JST / GV: buyer is not a local-government unit / VAT-group member (1 = yes, 2 = no).
    x.leaf("JST", "2")
    x.leaf("GV", "2")
    x.close("Podmiot2")

    totals = inv.totals()
    x.open("Fa")
    x.leaf("KodWaluty", inv.currency)
    # In a foreign currency, VAT is also stated in PLN (P_14_xW) and the rate is given per line.
    rate = inv.exchange_rate.rate if inv.exchange_rate is not None and inv.currency != "PLN" else None
    x.leaf("P_1", str(inv.issue_date))
    if inv.place is not None:
        x.leaf("P_1M", inv.place)
    x.leaf("P_2", inv.number)
    x.leaf("P_6", str(inv.sale_date))
    for total in totals.rates:
        net_field, tax_field = total.vat.fields
        x.leaf(net_field, total.net.xml())
        if tax_field is not None:
            x.leaf(tax_field, total.tax.xml())
            if rate is not None:
                x.leaf(f"{tax_field}W", rate.to_pln(total.tax).xml())
    x.leaf("P_15", totals.gross.xml())

    # Adnotacje: the "no special procedure" answers. 1 = applies, 2 = does not.
    x.open("Adnotacje")
    x.leaf("P_16", "2")  # cash accounting
    x.leaf("P_17", "2")  # self-billing
    x.leaf("P_18", "2")  # reverse charge
    x.leaf("P_18A", "2")  # split payment mechanism
    x.open("Zwolnienie")
    x.leaf("P_19N", "1")  # no VAT exemption
    x.close("Zwolnienie")
    x.open("NoweSrodkiTransportu")
    x.leaf("P_22N", "1")  # no new means of transport
    x.close("NoweSrodkiTransportu")
    x.leaf("P_23", "2")  # simplified triangular procedure
    x.open("PMarzy")
    x.leaf("P_PMarzyN", "1")  # no margin scheme
    x.close("PMarzy")
    x.close("Adnotacje")

    c = inv.correction
    if c is None:
        x.leaf("RodzajFaktury", "VAT")
        _lines(x, inv.lines, rate, before=False)
    else:
        x.leaf("RodzajFaktury", "KOR")
        x.leaf("PrzyczynaKorekty", c.reason)
        x.open("DaneFaKorygowanej")
        x.leaf("DataWystFaKorygowanej", str(c.original.issue_date))
        x.leaf("NrFaKorygowanej", c.original.number)
        x.leaf("NrKSeF", "1")
        x.leaf("NrKSeFFaKorygowanej", c.original.ksef_number)
        x.close("DaneFaKorygowanej")
        if c.buyer_before is not None:
            x.open("Podmiot2K")
            _identity(x, c.buyer_before, buyer=True)
            _address(x, c.buyer_before)
            x.close("Podmiot2K")
        # The original rows marked StanPrzed, then the rows as they are after the correction.
        _lines(x, c.before, rate, before=True)
        _lines(x, inv.lines, rate, before=False)

    # A correction that lowers the amount (or only fixes data) has nothing to pay.
    if c is None or int(totals.gross) > 0:
        _payment(x, inv)
    x.close("Fa")
    x.raw("</Faktura>")
    return x.text()


def _payment(x: _Xml, inv: Invoice) -> None:
    x.open("Platnosc")
    x.open("TerminPlatnosci")
    x.leaf("Termin", str(inv.due_date))
    x.close("TerminPlatnosci")
    x.leaf("FormaPlatnosci", PAYMENT_TRANSFER)
    x.open("RachunekBankowy")
    x.leaf("NrRB", ids.compact_account(inv.seller.bank_account))
    if inv.seller.swift is not None:
        x.leaf("SWIFT", inv.seller.swift)
    if inv.seller.bank_name is not None:
        x.leaf("NazwaBanku", inv.seller.bank_name)
    x.close("RachunekBankowy")
    x.close("Platnosc")


def _lines(x: _Xml, lines: list[Line], rate: Rate | None, *, before: bool) -> None:
    """`FaWiersz` rows numbered from 1; `before`: the original state on a correction (`StanPrzed`)."""
    for i, line in enumerate(lines, start=1):
        x.open("FaWiersz")
        x.leaf("NrWierszaFa", str(i))
        x.leaf("P_7", line.name)
        if line.pkwiu is not None:
            x.leaf("PKWiU", line.pkwiu)
        x.leaf("P_8A", line.unit)
        x.leaf("P_8B", line.quantity.xml())
        x.leaf("P_9A", line.net_price.xml())
        x.leaf("P_11", line.net().xml())
        x.leaf("P_12", line.vat.code)
        if rate is not None:
            x.leaf("KursWaluty", rate.xml())
        if before:
            x.leaf("StanPrzed", "1")
        x.close("FaWiersz")


def _party(x: _Xml, p: Party, *, buyer: bool) -> None:
    """`buyer`: only the buyer (Podmiot2) may be foreign; the seller always has a Polish NIP."""
    _identity(x, p, buyer=buyer)
    _address(x, p)
    if p.email is not None or p.phone is not None:
        x.open("DaneKontaktowe")
        if p.email is not None:
            x.leaf("Email", p.email)
        if p.phone is not None:
            x.leaf("Telefon", p.phone)
        x.close("DaneKontaktowe")


def _identity(x: _Xml, p: Party, *, buyer: bool) -> None:
    x.open("DaneIdentyfikacyjne")
    eu = p.eu_vat()
    if not (buyer and not p.is_polish):
        x.leaf("NIP", p.nip)
    elif eu is not None:
        x.leaf("KodUE", eu[0])
        x.leaf("NrVatUE", eu[1])
    elif p.tax_id is not None:
        x.leaf("KodKraju", p.country)
        x.leaf("NrID", p.foreign_id() or "")
    else:
        x.leaf("BrakID", "1")
    x.leaf("Nazwa", p.name)
    x.close("DaneIdentyfikacyjne")


def _address(x: _Xml, p: Party) -> None:
    x.open("Adres")
    x.leaf("KodKraju", p.country)
    x.leaf("AdresL1", p.address_line1)
    if p.address_line2 is not None:
        x.leaf("AdresL2", p.address_line2)
    x.close("Adres")


class _Xml:
    """Tiny indenting writer; values are escaped and whitespace-collapsed (FA(3) text types are `xsd:token`)."""

    def __init__(self) -> None:
        self._out: list[str] = []
        self._depth = 0

    def text(self) -> str:
        return "".join(self._out)

    def raw(self, text: str) -> None:
        self._line(text)

    def open(self, tag: str) -> None:
        self._line(f"<{tag}>")
        self._depth += 1

    def close(self, tag: str) -> None:
        self._depth -= 1
        self._line(f"</{tag}>")

    def leaf(self, tag: str, value: str) -> None:
        self._line(f"<{tag}>{escape(' '.join(value.split()))}</{tag}>")

    def _line(self, text: str) -> None:
        # Indentation starts inside <Faktura>, which is opened through raw().
        top = text.startswith(("<?xml", "<Faktura")) or text == "</Faktura>"
        self._out.append("\t" * (0 if top else self._depth + 1) + text + "\n")


def escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )
