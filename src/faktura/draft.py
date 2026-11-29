"""An invoice built from short text commands (`date 2026-09-30`, `last`, ...). JSON jobs and the browser form
go through these, so numbering and date defaults are the same everywhere. Pure: today's date and the numbering
come in through arguments and `Context`."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Protocol

from faktura.config import Config
from faktura.i18n import Lang
from faktura.model import Invoice, Line
from faktura.money import Money, Quantity, Vat

HELP = """\
add <qty> <unit> <net price> <vat%> <name...>   add a line: add 168 godz. 100 23 Usługi IT
rm <n>                                          remove line n
last                                            copy the lines of your previous invoice
buyer <key>                                     pick a buyer from config.json
lang pl|en                                      language of the PDF
date <YYYY-MM-DD|today>                         issue date (also moves sale date, due date and number)
sold <YYYY-MM-DD>, due <YYYY-MM-DD|+days>       sale date, payment due
number <text>, place <text|->                   invoice number, place of issue
show                                            preview
save                                            validate, write the PDF and keep the invoice
back                                            leave without saving"""

_USAGE_ADD = "usage: add <qty> <unit> <net price> <vat> <name...>, e.g. add 168 godz. 100 23 Usługi IT"
_FILE_WORD = {Lang.PL: "Faktura", Lang.EN: "Invoice"}
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class DraftError(ValueError):
    pass


@dataclass(frozen=True)
class Say:
    text: str


@dataclass(frozen=True)
class Save:
    pass


@dataclass(frozen=True)
class Leave:
    pass


Step = Say | Save | Leave
"""What the shell should do after a command."""


class Context(Protocol):
    """Lookups the draft needs from outside: numbering and the previous invoice."""

    def next_number(self, issue_date: date) -> str: ...

    def last_lines(self) -> tuple[str, list[Line]] | None: ...


class Draft:
    def __init__(self, config: Config, today: date, ctx: Context) -> None:
        buyer_key, buyer = config.buyer(None)
        self.today = today
        self.buyer_key = buyer_key
        self.invoice = Invoice(
            number=ctx.next_number(today),
            issue_date=today,
            sale_date=today,
            due_date=add_days(today, config.payment_days),
            place=config.place_of_issue,
            language=config.language,
            seller=config.seller.model_copy(deep=True),
            buyer=buyer,
            lines=[],
            currency=config.currency_for(buyer_key),
            created_at=_EPOCH,
        )
        self.payment_days = config.payment_days
        # Set once typed by hand, so date changes stop overriding them.
        self._custom_number = False
        self._custom_sale = False
        self._custom_due = False
        self._custom_currency = False

    def apply(self, line: str, config: Config, ctx: Context) -> Step:
        parts = line.strip().split(None, 1)
        name = parts[0] if parts else ""
        rest = parts[1].strip() if len(parts) > 1 else ""
        inv = self.invoice
        match name:
            case "":
                return Say("")
            case "add" | "a":
                inv.lines.append(parse_line(rest))
                said = self.preview()
            case "rm" | "remove":
                if not (rest.isascii() and rest.isdigit()):
                    raise DraftError("usage: rm <line number>")
                n = int(rest)
                if n == 0 or n > len(inv.lines):
                    raise DraftError(f"no line {n} (have {len(inv.lines)})")
                del inv.lines[n - 1]
                said = self.preview()
            case "last":
                found = ctx.last_lines()
                if found is None:
                    raise DraftError("no previous invoice yet")
                number, lines = found
                inv.lines = [line.model_copy(deep=True) for line in lines]
                said = f"lines copied from {number}\n{self.preview()}"
            case "buyer":
                key, buyer = config.buyer(rest)
                inv.buyer = buyer
                if not self._custom_currency:
                    inv.currency = config.currency_for(key)
                self.buyer_key = key
                said = f"buyer: {inv.buyer.name} ({inv.currency})"
            case "currency":
                code = rest.upper()
                if len(code) != 3 or not (code.isascii() and code.isalpha()):
                    raise DraftError("usage: currency <3-letter code>, e.g. currency EUR")
                inv.currency = code
                self._custom_currency = True
                said = f"currency: {inv.currency}"
            case "lang":
                try:
                    inv.language = Lang(rest.strip().lower())
                except ValueError:
                    raise DraftError(f"language '{rest}': use pl or en") from None
                said = f"language: {inv.language.value}"
            case "number":
                if not rest:
                    raise DraftError("usage: number <text>")
                inv.number = rest
                self._custom_number = True
                said = f"number: {rest}"
            case "date":
                self._set_issue_date(parse_date(rest, self.today), ctx)
                said = self.preview()
            case "sold":
                inv.sale_date = parse_date(rest, inv.issue_date)
                self._custom_sale = True
                said = f"sale date: {inv.sale_date}"
            case "due":
                if rest.startswith("+"):
                    days = rest[1:]
                    if not re.fullmatch(r"[+-]?\d+", days):
                        raise DraftError("usage: due +14")
                    inv.due_date = add_days(inv.issue_date, int(days))
                else:
                    inv.due_date = parse_date(rest, inv.issue_date)
                self._custom_due = True
                said = f"payment due: {inv.due_date}"
            case "place":
                inv.place = rest if rest and rest != "-" else None
                said = f"place of issue: {inv.place if inv.place is not None else '(none)'}"
            case "show" | "s":
                said = self.preview()
            case "save":
                return Save()
            case "help" | "?":
                said = HELP
            case "back" | "quit" | "q":
                return Leave()
            case _:
                raise DraftError(f"unknown command '{name}' (try: help)")
        return Say(said)

    def _set_issue_date(self, issue_date: date, ctx: Context) -> None:
        inv = self.invoice
        inv.issue_date = issue_date
        if not self._custom_sale:
            inv.sale_date = issue_date
        if not self._custom_due:
            inv.due_date = add_days(issue_date, self.payment_days)
        if not self._custom_number:
            inv.number = ctx.next_number(issue_date)

    def preview(self) -> str:
        inv = self.invoice
        lang = inv.language
        out = [
            f"{_FILE_WORD[lang]} {inv.number} ({lang.value}): issued {inv.issue_date}, sold {inv.sale_date}, "
            f"due {inv.due_date}",
            f"buyer: {inv.buyer.name} ({inv.buyer.id_text()})",
        ]
        if not inv.lines:
            out.append("no lines yet: add <qty> <unit> <net price> <vat%> <name...>, or `last`")
            return "\n".join(out)
        for i, line in enumerate(inv.lines, start=1):
            out.append(
                f"{i:>3}. {line.name} | {line.quantity.display(lang)} {line.unit} x "
                f"{line.net_price.display(lang)} | {line.vat.label} | net {line.net().display(lang)}"
            )
        t = inv.totals()
        out.append(
            f"net {t.net.display(lang)} + VAT {t.tax.display(lang)} = {t.gross.display(lang)} {inv.currency}"
        )
        return "\n".join(out)


def parse_line(args: str) -> Line:
    """`<qty> <unit> <net price> <vat> <name...>`; the name is the rest of the line, no quotes needed.
    `<vat>` is `23`, `8`, `5`, `np I` or `np II`."""
    words = args.split()
    if len(words) < 4:
        raise DraftError(_USAGE_ADD)
    qty, unit, price, vat, *name_words = words
    if vat.lower() == "np" and name_words and name_words[0] in ("I", "II"):
        vat = f"np {name_words.pop(0)}"
    name = " ".join(name_words)
    if not name:
        raise DraftError(_USAGE_ADD)
    return Line(
        name=name, quantity=Quantity.parse(qty), unit=unit, net_price=Money.parse(price), vat=Vat(vat)
    )


def parse_date(text: str, today: date) -> date:
    text = text.strip()
    if text in ("today", ""):
        return today
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            raise ValueError
        return date.fromisoformat(text)
    except ValueError:
        raise DraftError(f"'{text}' is not a date (YYYY-MM-DD)") from None


def add_days(day: date, days: int) -> date:
    try:
        return day + timedelta(days=days)
    except OverflowError as e:
        raise DraftError(str(e)) from None
