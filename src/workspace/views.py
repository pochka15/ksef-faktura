"""Derived values for display, computed once here so neither the JSON jobs nor the page recompute them:
totals as printed, line rows, the one-line summary of a stored invoice."""

from __future__ import annotations

from datetime import date

from faktura import words
from faktura.env import Env
from faktura.i18n import Lang
from faktura.model import Invoice, Line, Model, Totals
from faktura.money import Money
from workspace.store import Stored


class Summary(Model):
    """One stored invoice in a list (also the `summary` of JSON jobs)."""

    number: str
    slug: str
    issue_date: date
    buyer: str
    language: Lang
    lines: int
    net: str
    vat: str
    gross: str
    gross_text: str
    currency: str
    corrects: str | None
    sent: dict[str, str]
    """KSeF number by environment name, for each environment the invoice was sent to."""


class TotalsView(Model):
    """Totals as printed, in the invoice currency. For a correction these are the differences."""

    net: str
    vat: str
    gross: str
    currency: str
    in_words: str
    vat_pln: str | None
    """For a foreign currency: the VAT converted to PLN."""
    correction: bool
    refund: bool
    """The buyer gets money back."""
    due: str


class LineView(Model):
    name: str
    quantity: str
    unit: str
    net_price: str
    vat: str
    net: str


def summary(stored: Stored) -> Summary:
    inv = stored.invoice
    t = inv.totals()
    sent = {env.value: r.ksef_number for env in Env if (r := stored.sent(env)) is not None}
    return Summary(
        number=inv.number,
        slug=inv.slug(),
        issue_date=inv.issue_date,
        buyer=inv.buyer.name,
        language=inv.language,
        lines=len(inv.lines),
        net=t.net.xml(),
        vat=t.tax.xml(),
        gross=t.gross.xml(),
        gross_text=t.gross.display(inv.language),
        currency=inv.currency,
        corrects=inv.correction.original.number if inv.correction else None,
        sent=sent,
    )


def totals_view(inv: Invoice) -> TotalsView:
    lang = inv.language
    t = inv.totals()
    rate = inv.exchange_rate if inv.currency != "PLN" else None
    return TotalsView(
        net=t.net.display(lang),
        vat=t.tax.display(lang),
        gross=t.gross.display(lang),
        currency=inv.currency,
        in_words=words.amount(Money(abs(int(t.gross))), inv.currency, lang),
        vat_pln=rate.rate.to_pln(t.tax).display(lang) if rate else None,
        correction=inv.correction is not None,
        refund=int(t.gross) < 0,
        due=Money(abs(int(t.gross))).display(lang),
    )


def lines_view(lines: list[Line], lang: Lang) -> list[LineView]:
    return [
        LineView(
            name=line.name,
            quantity=line.quantity.display(lang),
            unit=line.unit,
            net_price=line.net_price.display(lang),
            vat=line.vat.label,
            net=line.net().display(lang),
        )
        for line in lines
    ]


def gross_of(lines: list[Line], lang: Lang) -> str:
    return Totals.of(lines).gross.display(lang)
