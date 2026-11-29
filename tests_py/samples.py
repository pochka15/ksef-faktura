"""Fake invoices shared by the tests (ported from `sample()` & co. in the Rust `invoice.rs` tests)."""

from datetime import UTC, date, datetime
from pathlib import Path

from faktura.i18n import Lang
from faktura.model import Correction, ExchangeRate, Invoice, Line, Original, Party, Seller
from faktura.money import Money, Quantity, Rate, Vat

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
EXAMPLE_CONFIG = ROOT / "examples" / "config.example.json"
TODAY = date(2026, 10, 8)


def party(name: str, nip: str) -> Party:
    return Party(name=name, nip=nip, address_line1="ul. Testowa 1", address_line2="00-001 Warszawa")


def line(name: str, qty: str, price: str, vat: Vat) -> Line:
    return Line(name=name, quantity=Quantity.parse(qty), unit="godz.", net_price=Money.parse(price), vat=vat)


def sample() -> Invoice:
    """Fake data only; mirrors the shape of a monthly IT services invoice."""
    seller_party = party("Jan Kowalski", "5265877635")
    return Invoice(
        number="1/09/2026",
        issue_date=date(2026, 9, 30),
        sale_date=date(2026, 9, 30),
        due_date=date(2026, 10, 7),
        language=Lang.PL,
        seller=Seller(
            **{**seller_party.model_dump(), "phone": "500600700"},
            bank_account="61 1090 1014 0000 0712 1981 2874",
            bank_name="Bank Testowy",
            issuer_name="Jan Kowalski",
        ),
        buyer=party("Klient Sp. z o.o. & Co", "1111111111"),
        lines=[line("Usługi IT", "168", "100", Vat.R23)],
        created_at=datetime(2026, 9, 30, 10, 0, 0, tzinfo=UTC),
    )


def sample_correction() -> Invoice:
    """Fake data only: 1/09/2026 corrected from 168 to 160 hours."""
    original = sample()
    inv = sample()
    inv.number = "KOR/1/09/2026"
    inv.issue_date = date(2026, 10, 8)
    inv.due_date = date(2026, 10, 15)
    inv.lines = [line("Usługi IT", "160", "100", Vat.R23)]
    inv.correction = Correction(
        reason="Błędna liczba godzin",
        original=Original(
            number=original.number,
            issue_date=original.issue_date,
            ksef_number="5265877635-20260930-0102030405A1-B2",
        ),
        before=original.lines,
        buyer_before=None,
    )
    return inv


def sample_foreign() -> Invoice:
    """Fake data only: services to a UK company, in EUR, not subject to Polish VAT (np I)."""
    inv = sample()
    inv.number = "1/08/2026"
    inv.issue_date = date(2026, 9, 7)
    inv.sale_date = date(2026, 8, 1)
    inv.due_date = date(2026, 9, 21)
    inv.place = "Warszawa"
    inv.seller.bank_account = "PL61 1090 1014 0000 0712 1981 2874"
    inv.seller.swift = "WBKPPLPP"
    inv.buyer = Party(
        name="Example Studio Ltd",
        tax_id="GB123456789",
        address_line1="1 Example Street",
        address_line2="EC1A 1AA London",
        country="GB",
    )
    web = line("Usługi projektowania stron internetowych / Web design services", "156,2", "25", Vat.NP_I)
    web.pkwiu = "62.10.B"
    inv.lines = [web]
    inv.currency = "EUR"
    inv.exchange_rate = ExchangeRate(
        rate=Rate.parse("4.3128"), table="147/A/NBP/2026", date=date(2026, 7, 31)
    )
    return inv
