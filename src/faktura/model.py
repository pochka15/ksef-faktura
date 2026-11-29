"""The invoice as this app stores it (`invoice.json`), with totals computed the way FA(3) wants them."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field

from faktura import countries
from faktura.i18n import Lang
from faktura.money import Money, Quantity, Rate, Vat


class Model(BaseModel):
    """Typos in hand-edited files surface; defaulted fields still count as present in the generated schema."""

    model_config = ConfigDict(extra="forbid", json_schema_serialization_defaults_required=True)


def _squash(text: str) -> str:
    return "".join(text.split())


class Party(Model):
    """Seller or buyer. Addresses are two free-text lines (FA(3) `AdresL1` / `AdresL2`). Polish parties have a
    `nip`; foreign buyers a `tax_id` (EU VAT number or any other tax number) instead."""

    name: str
    nip: str = ""
    tax_id: str | None = None
    address_line1: str
    address_line2: str | None = None
    country: str = "PL"
    phone: str | None = None
    email: str | None = None

    @property
    def is_polish(self) -> bool:
        return self.country == "PL"

    def id_text(self) -> str:
        """What identifies the party on the invoice: the NIP, else the foreign tax id."""
        return self.nip if self.is_polish or self.tax_id is None else self.tax_id

    def foreign_id(self) -> str | None:
        """Non-EU tax id for `NrID`, without the country prefix (`GB123456789` -> `123456789`)."""
        if self.tax_id is None:
            return None
        id_ = _squash(self.tax_id)
        rest = id_.removeprefix(self.country)
        return rest if id_.startswith(self.country) and rest else id_

    def eu_vat(self) -> tuple[str, str] | None:
        """EU VAT number split into `KodUE` + `NrVatUE` (prefix dropped from the number if written)."""
        prefix = countries.eu_vat_prefix(self.country)
        if prefix is None or self.tax_id is None:
            return None
        id_ = _squash(self.tax_id)
        return prefix, id_.removeprefix(prefix)


class Seller(Party):
    bank_account: str
    bank_name: str | None = None
    swift: str | None = None  # SWIFT/BIC, useful for payments from abroad
    issuer_name: str | None = None  # printed above "signature of the person authorised to issue"


class Line(Model):
    name: str
    quantity: Quantity
    unit: str
    net_price: Money
    vat: Vat
    pkwiu: str | None = None  # PKWiU classification symbol, e.g. `62.10.B`

    def net(self) -> Money:
        return self.quantity.times(self.net_price)


class ExchangeRate(Model):
    """NBP average rate (table A) of the last business day before the sale date (art. 31a ustawy o VAT)."""

    rate: Rate  # PLN per unit of the invoice currency
    table: str  # e.g. `147/A/NBP/2026`
    date: date  # the table's publication date


class Original(Model):
    """The corrected invoice as it is in KSeF (FA(3) `DaneFaKorygowanej`)."""

    number: str
    issue_date: date
    ksef_number: str


class Correction(Model):
    """What a correcting invoice corrects: the original's lines (and buyer) before the correction."""

    reason: str  # printed and sent as `PrzyczynaKorekty`
    original: Original
    before: list[Line]
    buyer_before: Party | None = None  # FA(3) `Podmiot2K`


class RateTotal(Model):
    vat: Vat
    net: Money
    tax: Money

    @property
    def gross(self) -> Money:
        return self.net + self.tax


class Totals(Model):
    rates: list[RateTotal]  # one per rate used, highest rate first
    net: Money
    tax: Money
    gross: Money

    @classmethod
    def from_rates(cls, rates: list[RateTotal]) -> Totals:
        net = Money(sum(r.net for r in rates))
        tax = Money(sum(r.tax for r in rates))
        return cls(rates=rates, net=net, tax=tax, gross=net + tax)

    @classmethod
    def of(cls, lines: list[Line]) -> Totals:
        """VAT is computed per rate on the summed net values (not per line), as FA(3) `P_14_x` expects."""
        rates = []
        for vat in Vat:
            net = Money(sum(line.net() for line in lines if line.vat == vat))
            if any(line.vat == vat for line in lines):
                rates.append(RateTotal(vat=vat, net=net, tax=vat.of(net)))
        return cls.from_rates(rates)

    def minus(self, before: Totals) -> Totals:
        """Per rate `self - before`, for every rate used on either side (a correction's amounts)."""
        find = lambda t, vat: next((r for r in t.rates if r.vat == vat), None)  # noqa: E731
        rates = []
        for vat in Vat:
            a, b = find(self, vat), find(before, vat)
            if a is None and b is None:
                continue
            zero = RateTotal(vat=vat, net=Money(0), tax=Money(0))
            a, b = a or zero, b or zero
            rates.append(RateTotal(vat=vat, net=a.net - b.net, tax=a.tax - b.tax))
        return Totals.from_rates(rates)


class Invoice(Model):
    number: str
    issue_date: date
    sale_date: date
    due_date: date
    place: str | None = None
    language: Lang
    seller: Seller
    buyer: Party
    lines: list[Line]
    currency: str = "PLN"  # ISO 4217 (FA(3) `KodWaluty`)
    exchange_rate: ExchangeRate | None = None  # needed when currency is not PLN
    correction: Correction | None = None  # set on a correcting invoice (KOR); `lines` are the state after
    created_at: datetime  # `DataWytworzeniaFa`: fixed at generation so re-renders give the same XML

    NO_DUMP: ClassVar[tuple[str, ...]] = ()

    def totals(self) -> Totals:
        """The amounts the invoice states: its lines' totals, or for a correction after - before."""
        after = Totals.of(self.lines)
        return after if self.correction is None else after.minus(Totals.of(self.correction.before))

    def slug(self) -> str:
        return slug(self.number)

    def to_json(self) -> str:
        """As stored on disk: unset optionals and a PLN currency left out."""
        data = self.model_dump(mode="json", exclude_none=True)
        if data["currency"] == "PLN":
            del data["currency"]
        return _json(data)


def _json(data: dict) -> str:
    import json

    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def slug(number: str) -> str:
    """File-system friendly number: `1/09/2026` -> `1-09-2026`."""
    return "".join(c if c.isalnum() or c == "-" else "-" for c in number.strip())


def number_for(n: int, issue_date: date) -> str:
    """`{n}/{mm}/{yyyy}` with n counting invoices already issued in that month."""
    return f"{n}/{issue_date.month:02d}/{issue_date.year}"


def now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


__all__ = ["Correction", "ExchangeRate", "Field", "Invoice", "Line", "Original", "Party", "Seller", "Totals"]
