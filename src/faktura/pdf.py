"""Renders the invoice PDF with Typst: `assets/invoice.typ` is the layout, this module only formats the values
(amounts, words, labels) into the JSON the template reads from `sys.inputs.data`."""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path
from typing import Any

import typst

from faktura import countries, ids, words
from faktura.i18n import Lang
from faktura.model import ExchangeRate, Invoice, Line, Party, Totals
from faktura.money import Money

_ASSETS = resources.files("faktura") / "assets"


def render(invoice: Invoice, ksef_number: str | None = None) -> bytes:
    """The invoice as PDF bytes. `ksef_number` is printed once KSeF production has accepted the invoice.

    Only the bundled Liberation Sans is used, so the output does not depend on the machine's fonts."""
    source = (_ASSETS / "invoice.typ").read_bytes()
    with resources.as_file(_ASSETS / "fonts") as fonts:
        try:
            return typst.compile(
                source,
                font_paths=[Path(str(fonts))],  # type: ignore[arg-type]  # the stubs say bytes
                ignore_system_fonts=True,
                sys_inputs={"data": json.dumps(data(invoice, ksef_number), ensure_ascii=False)},
                timestamp=int(invoice.created_at.timestamp()),
            )
        except Exception as e:
            raise ValueError(f"PDF layout failed: {e}") from e


def file_stem(invoice: Invoice) -> str:
    """`Faktura 1-09-2026`, `Invoice 1-09-2026`."""
    return f"{invoice.language.file_word} {invoice.slug()}"


def data(inv: Invoice, ksef_number: str | None = None) -> dict[str, Any]:
    """What the template reads: everything already formatted for the reader."""
    lang = inv.language
    totals = inv.totals()
    total, rates = _totals_json(totals, lang)
    with_countries = not inv.seller.is_polish or not inv.buyer.is_polish

    def cur(m: Money) -> str:
        return f"{m.display(lang)} {inv.currency}"

    # A correction prints the original's rows and the corrected ones; its totals are the difference.
    correction = None
    if (c := inv.correction) is not None:

        def side(lines: list[Line]) -> dict[str, Any]:
            side_total, side_rates = _totals_json(Totals.of(lines), lang)
            return {"lines": _lines_json(lines, lang), "total": side_total, "rates": side_rates}

        correction = {
            "number": c.original.number,
            "issue_date": c.original.issue_date.isoformat(),
            "ksef_number": c.original.ksef_number,
            "reason": c.reason,
            "buyer_before": _party(c.buyer_before, lang, with_countries) if c.buyer_before else None,
            "before": side(c.before),
            "after": side(inv.lines),
        }
    due = Money(abs(totals.gross))
    # Country names only when someone is abroad; domestic invoices look as before.
    foreign = inv.currency != "PLN"
    return {
        "lang": lang.code,
        "labels": lang.labels(),
        "number": inv.number,
        "issue_date": inv.issue_date.isoformat(),
        "sale_date": inv.sale_date.isoformat(),
        "place": inv.place,
        "ksef_number": ksef_number,
        "seller": _party(inv.seller, lang, with_countries),
        "buyer": _party(inv.buyer, lang, with_countries),
        "due": inv.due_date.isoformat(),
        "bank": inv.seller.bank_name,
        "account": ids.format_account(inv.seller.bank_account),
        "swift": inv.seller.swift,
        "account_currency": inv.currency if foreign else None,
        "lines": _lines_json(inv.lines, lang),
        "total": total,
        "rates": rates,
        "correction": correction,
        "refund": totals.gross < 0,
        "to_pay": cur(due),
        "paid": cur(Money(0)),
        "remaining": cur(due),
        "in_words": words.amount(due, inv.currency, lang),
        "fx": _exchange_lines(inv, inv.exchange_rate, totals.tax) if foreign and inv.exchange_rate else None,
        "issuer_name": inv.seller.issuer_name,
    }


def _lines_json(lines: list[Line], lang: Lang) -> list[dict[str, str]]:
    rows = []
    for i, line in enumerate(lines, 1):
        net = line.net()
        tax = line.vat.of(net)
        rows.append(
            {
                "lp": str(i),
                "name": _line_name(line),
                "qty": line.quantity.display(lang),
                "unit": line.unit,
                "net_price": line.net_price.display(lang),
                "net_value": net.display(lang),
                "vat_rate": line.vat.label,
                "vat_amount": tax.display(lang),
                "gross": Money(net + tax).display(lang),
            }
        )
    return rows


def _totals_json(t: Totals, lang: Lang) -> tuple[dict[str, str], list[dict[str, str]]]:
    """The "Razem" row and one "W tym" row per rate."""
    rates = [
        {
            "rate": r.vat.label,
            "net": r.net.display(lang),
            "vat": r.tax.display(lang),
            "gross": r.gross.display(lang),
        }
        for r in t.rates
    ]
    return {"net": t.net.display(lang), "vat": t.tax.display(lang), "gross": t.gross.display(lang)}, rates


def _line_name(line: Line) -> str:
    """The PKWiU symbol is printed after the name unless the name already contains it."""
    if line.pkwiu is not None and line.pkwiu not in line.name:
        return f"{line.name} (PKWiU {line.pkwiu})"
    return line.name


def _exchange_lines(inv: Invoice, fx: ExchangeRate, tax: Money) -> list[str]:
    """`Kurs waluty PLN/EUR 4,3128, tabela kursów średnich NBP nr 147/A/NBP/2026 / z dnia 2026-07-31` and the
    VAT in PLN, as Polish invoices in a foreign currency state them."""
    lang = inv.language
    rate, vat = fx.rate.display(lang), fx.rate.to_pln(tax).display(lang)
    c = inv.currency
    if lang == Lang.PL:
        return [
            f"Kurs waluty PLN/{c} {rate}, tabela kursów średnich NBP nr {fx.table} / z dnia {fx.date.isoformat()}",
            f"Przeliczona kwota VAT: {vat} PLN",
        ]
    return [
        f"Exchange rate PLN/{c} {rate}, NBP average rates table no. {fx.table} of {fx.date.isoformat()}",
        f"VAT converted to PLN: {vat} PLN",
    ]


def _party(p: Party, lang: Lang, with_country: bool) -> dict[str, Any]:
    address = p.address_line1 if p.address_line2 is None else f"{p.address_line1}, {p.address_line2}"
    if with_country:
        address = f"{address}, {countries.name(p.country, lang)}"
    return {
        "name": p.name,
        "address": address,
        "nip": p.id_text(),
        "id_label": "nip" if p.is_polish else "tax_id",
        "phone": p.phone,
        "email": p.email,
    }
