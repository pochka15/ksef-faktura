"""Checks before anything leaves the machine: our own rules (checksums, dates, text) and the official
FA(3) XSD via lxml, fully offline."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from functools import cache
from importlib import resources

import lxml.etree as etree

from faktura import countries, ids
from faktura.model import Invoice, Party
from faktura.money import Vat


class SchemaError(ValueError):
    """The XML is not valid FA(3)."""


@dataclass
class Problems:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def is_ok(self) -> bool:
        return not self.errors

    def render(self) -> str:
        lines = [f"error: {e}" for e in self.errors]
        lines += [f"warning: {w}" for w in self.warnings]
        return "\n".join(lines)


def check(inv: Invoice, today: date) -> Problems:
    """Rules KSeF would reject (errors) or that look like a typo (warnings). `today` is the local date."""
    p = Problems()
    _party(p, "seller", inv.seller, False)
    _party(p, "buyer", inv.buyer, True)
    _currency(p, inv)
    if inv.seller.swift is not None and not _swift_is_valid(inv.seller.swift):
        p.errors.append(f"seller SWIFT '{inv.seller.swift}' should be 8 or 11 letters/digits like BPKOPLPW")
    if not ids.account_is_valid(inv.seller.bank_account):
        p.errors.append(
            f"seller bank account '{inv.seller.bank_account}' is not a valid 26-digit Polish account number"
        )
    if not inv.number.strip():
        p.errors.append("invoice number is empty")
    # A correction may remove every line (the whole invoice is cancelled).
    if not inv.lines and inv.correction is None:
        p.errors.append("no lines: add at least one")
    _correction(p, inv)
    for n, line in enumerate(inv.lines, start=1):
        if not line.name.strip() or not line.unit.strip():
            p.errors.append(f"line {n}: name and unit are required")
        if len(line.name) > 512:
            p.errors.append(f"line {n}: name longer than 512 characters")
        if int(line.net_price) <= 0:
            p.errors.append(f"line {n}: net price must be positive")
        if line.pkwiu is not None and (not line.pkwiu.strip() or len(line.pkwiu) > 50):
            p.errors.append(f"line {n}: PKWiU must be 1 to 50 characters")
        eu = countries.eu_vat_prefix(inv.buyer.country) is not None
        if line.vat in (Vat.NP_I, Vat.NP_II) and inv.buyer.is_polish:
            p.warnings.append(
                f"line {n}: 'np' (not subject to Polish VAT) with a Polish buyer; is the rate right?"
            )
        elif line.vat == Vat.NP_I and not inv.buyer.is_polish and eu:
            p.warnings.append(
                f"line {n}: services to an EU business are usually 'np II' (art. 100 ust. 1 pkt 4), not 'np I'"
            )
        elif line.vat == Vat.NP_II and not inv.buyer.is_polish and not eu:
            p.warnings.append(
                f"line {n}: 'np II' is for EU business buyers; outside the EU it is usually 'np I'"
            )
    if inv.issue_date > today:
        p.errors.append(f"issue date {inv.issue_date} is in the future (KSeF rejects that)")
    if inv.due_date < inv.issue_date:
        p.errors.append(f"payment due {inv.due_date} is before the issue date {inv.issue_date}")
    # A correction keeps the original's sale date, usually from an earlier month.
    if inv.correction is None and (
        inv.sale_date.year != inv.issue_date.year or inv.sale_date.month != inv.issue_date.month
    ):
        p.warnings.append(
            f"sale date {inv.sale_date} is in a different month than the issue date {inv.issue_date}"
        )
    for text in _texts(inv):
        bad = next((c for c in text if not _allowed_char(c)), None)
        if bad is not None:
            p.errors.append(f"character U+{ord(bad):04X} in '{text}' is not allowed in KSeF XML")
    return p


def _party(p: Problems, who: str, party: Party, buyer: bool) -> None:
    if not party.name.strip() or not party.address_line1.strip():
        p.errors.append(f"{who}: name and address are required")
    errors, warnings = identity(who, party, buyer)
    p.errors.extend(errors)
    p.warnings.extend(warnings)
    if party.phone is not None and len(party.phone) > 16:
        p.errors.append(f"{who}: phone longer than 16 characters")


def identity(who: str, party: Party, buyer: bool) -> tuple[list[str], list[str]]:
    """Country and tax id rules, shared with the config check. Returns (errors, warnings).
    Polish parties need a valid NIP; a foreign buyer has `tax_id` instead (EU VAT number or other tax id)."""
    errors: list[str] = []
    warnings: list[str] = []
    if not countries.is_code(party.country):
        errors.append(f"{who}: country must be a 2-letter code like PL or GB")
    elif not party.is_polish and not buyer:
        errors.append(f"{who}: the seller must be Polish (country PL)")
    if party.is_polish:
        if not ids.nip_is_valid(party.nip):
            errors.append(f"{who} NIP '{party.nip}' is not valid (10 digits, no dashes, checksum)")
        if party.tax_id is not None:
            errors.append(f"{who}: tax_id is for foreign buyers; Polish ones have a nip")
        return errors, warnings
    if party.nip:
        errors.append(f"{who}: a foreign buyer has no Polish NIP; put '{party.nip}' into tax_id instead")
    eu = party.eu_vat()
    if party.tax_id is None:
        warnings.append(f"{who}: no tax_id, the invoice will say the buyer has none")
    elif eu is not None:
        prefix, number = eu
        ok = 1 <= len(number) <= 12 and all(
            (c.isascii() and c.isdigit()) or ("A" <= c <= "Z") or c in "+*" for c in number
        )
        if not ok:
            errors.append(
                f"{who}: EU VAT number '{number}' (after the {prefix} prefix) must be 1-12 digits/capital letters"
            )
    elif not party.tax_id.strip() or len(party.tax_id) > 50:
        errors.append(f"{who}: tax_id must be 1 to 50 characters")
    return errors, warnings


def _correction(p: Problems, inv: Invoice) -> None:
    c = inv.correction
    if c is None:
        return
    if not c.reason.strip():
        p.errors.append("correction: write the reason (e.g. 'błędna liczba godzin')")
    if len(c.reason) > 256:
        p.errors.append("correction: reason longer than 256 characters")
    if not c.original.ksef_number.strip():
        p.errors.append(
            f"correction: {c.original.number} has no KSeF number (only invoices in KSeF are corrected)"
        )
    if c.original.number == inv.number:
        p.errors.append("correction: needs its own number, not the original's")
    if inv.issue_date < c.original.issue_date:
        p.errors.append(
            f"correction: issue date {inv.issue_date} is before the original's {c.original.issue_date}"
        )
    if inv.lines == c.before and c.buyer_before is None:
        p.errors.append(f"correction: nothing changed compared with {c.original.number}")


def _currency(p: Problems, inv: Invoice) -> None:
    """A foreign currency needs the NBP rate that converts its VAT to PLN."""
    code = inv.currency
    if len(code) != 3 or not all("A" <= c <= "Z" for c in code):
        p.errors.append(f"currency '{code}' must be a 3-letter code like PLN or EUR")
        return
    rate = inv.exchange_rate
    if rate is None and code == "PLN":
        return
    if code == "PLN":
        p.warnings.append("exchange rate given, but the invoice is in PLN; it is ignored")
    elif rate is None:
        p.errors.append(f"an invoice in {code} needs the NBP exchange rate (rate, table number and date)")
    else:
        if not rate.table.strip():
            p.errors.append("exchange rate: NBP table number is missing (e.g. 147/A/NBP/2026)")
        if rate.date >= inv.sale_date:
            p.warnings.append(
                f"exchange rate dated {rate.date} should be from the last business day before the sale date "
                f"{inv.sale_date}"
            )


def _swift_is_valid(swift: str) -> bool:
    return (
        len(swift) in (8, 11)
        and swift.isascii()
        and swift[:6].isalpha()
        and swift[:6].isupper()
        and all(c.isdigit() or c.isupper() for c in swift[6:])
    )


def _texts(inv: Invoice) -> list[str]:
    out = [inv.number]
    for party in (inv.seller, inv.buyer):
        out += [party.name, party.address_line1]
        out += [t for t in (party.address_line2, party.tax_id) if t is not None]
    for line in inv.lines:
        out += [line.name, line.unit]
        if line.pkwiu is not None:
            out.append(line.pkwiu)
    if inv.correction is not None:
        out.append(inv.correction.reason)
    return out


def _allowed_char(c: str) -> bool:
    """KSeF 2.4+ rejects control characters, private-use and non-characters ("unrecommended Unicode")."""
    u = ord(c)
    return not (
        (unicodedata.category(c) == "Cc" and c not in "\t\n\r")
        or 0xE000 <= u <= 0xF8FF
        or 0xFDD0 <= u <= 0xFDEF
        or u & 0xFFFE == 0xFFFE
    )


@cache
def _schema() -> etree.XMLSchema:
    with resources.as_file(resources.files("faktura") / "assets" / "xsd") as folder:
        return etree.XMLSchema(etree.parse(str(folder / "FA3.xsd")))


def xsd(xml: str) -> None:
    """Validates against the bundled FA(3) XSD. Raises `SchemaError` listing what does not match."""
    schema = _schema()
    try:
        doc = etree.fromstring(xml.encode("utf-8"))
    except etree.XMLSyntaxError as e:
        raise SchemaError(f"XML is not well-formed: {e}") from None
    if schema.validate(doc):
        return
    reasons = [re.sub(r"\{[^}]*\}", "", e.message) for e in schema.error_log]
    raise SchemaError("XML does not match the FA(3) schema:\n  " + "\n  ".join(reasons))
