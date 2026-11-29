"""The invoice a JSON job (or the page's form) describes. Unset fields get the same defaults everywhere: next free
number for the issue month, sale date = issue date, due = issue date + payment_days."""

from __future__ import annotations

from datetime import date

from faktura.draft import Draft, Leave, Save
from faktura.i18n import Lang
from faktura.model import Correction, ExchangeRate, Line, Model
from workspace import ops
from workspace.workspace import Workspace


class GenerateJob(Model):
    buyer: str | None = None
    language: Lang | None = None
    number: str | None = None
    issue_date: date | None = None
    sale_date: date | None = None
    due_date: date | None = None
    place: str | None = None
    currency: str | None = None
    """e.g. `EUR`; default: the buyer's currency from config, else the config's `currency` (PLN)."""
    exchange_rate: ExchangeRate | None = None
    """For a foreign currency: `{"rate": "4.3128", "table": "147/A/NBP/2026", "date": "2026-07-31"}`. Left out,
    a JSON job fetches it from NBP (last business day before the sale date)."""
    corrects: str | None = None
    """Number of an invoice already in KSeF: makes this a correcting invoice (KOR) of it. `lines` are then all
    lines as they should be after the correction; number, sale date, language, buyer, currency and rate default
    to (and currency and rate stay) the original's. Default number: `KOR/<original number>`."""
    reason: str | None = None
    """Why the invoice is corrected (required with `corrects`), e.g. "błędna liczba godzin"."""
    from_last: bool = False
    """Copy the lines of the previous invoice (then `lines`, if given, are added after them)."""
    lines: list[Line] = []
    dry_run: bool = False


def build(ws: Workspace, job: GenerateJob) -> Draft:
    g = job.model_copy()
    config = ws.config()
    found = ops.original(ws, g.corrects) if g.corrects is not None else None
    own_buyer = g.buyer is not None
    if found is not None:
        o = found[0].invoice
        if g.currency is not None and g.currency.upper() != o.currency.upper():
            raise ValueError(f"a correction keeps the currency of {o.number} ({o.currency})")
        g.currency = o.currency
        if g.number is None:
            g.number = f"KOR/{o.number}"
        g.sale_date = g.sale_date or o.sale_date
        g.language = g.language or o.language
    elif g.reason is not None:
        raise ValueError("'reason' is for corrections: say which invoice with 'corrects'")

    draft = Draft(config, ws.today, ws)
    # The same commands the terminal editor runs, so numbering and date defaults behave identically.
    commands = [
        f"buyer {g.buyer}" if g.buyer is not None else None,
        f"lang {g.language.code}" if g.language is not None else None,
        f"date {g.issue_date}" if g.issue_date is not None else None,
        f"sold {g.sale_date}" if g.sale_date is not None else None,
        f"due {g.due_date}" if g.due_date is not None else None,
        f"number {g.number}" if g.number is not None else None,
        f"place {g.place}" if g.place is not None else None,
        f"currency {g.currency}" if g.currency is not None else None,
        "last" if g.from_last else None,
    ]
    for command in filter(None, commands):
        step = draft.apply(command, config, ws)
        if isinstance(step, Save | Leave):
            raise AssertionError("job commands never save or leave")
    draft.invoice.lines.extend(g.lines)
    draft.invoice.exchange_rate = g.exchange_rate
    if found is not None:
        stored, reference = found
        o = stored.invoice
        inv = draft.invoice
        if not own_buyer:
            inv.buyer = o.buyer.model_copy(deep=True)
        inv.exchange_rate = o.exchange_rate  # the original's rate applies to its correction too
        other = next((n for n in ops.corrections_of(ws, o.number) if n != inv.number), None)
        if other is not None:
            raise ValueError(
                f"{o.number} is already corrected by {other}; change {other} instead "
                "(a second correction is not supported)"
            )
        inv.correction = Correction(
            reason=(g.reason or "").strip(),
            original=reference,
            before=o.lines,
            buyer_before=o.buyer if inv.buyer != o.buyer else None,
        )
    return draft
