"""The endpoints as plain functions `(Workspace, request) -> reply`, tested without HTTP. `urls.py` routes to them.
What the page can ask for; no logic of its own beyond turning typed form text into a `GenerateJob`."""

from datetime import date
from pathlib import Path
from typing import NamedTuple

from faktura import inspect, pdf, validate
from faktura.env import Env
from faktura.i18n import Lang
from faktura.model import ExchangeRate, Invoice, Line, slug
from faktura.money import Money, Quantity, Rate, Vat
from ksef_api import rate_before
from server.wire import (
    BuyerView,
    CompareQuery,
    CompareReply,
    CorrectionRef,
    CorrectionView,
    Diff,
    DraftReply,
    FetchReply,
    FetchReq,
    Form,
    FormLine,
    FormRate,
    FormReq,
    InvoiceReply,
    LastInvoice,
    NbpReply,
    NbpReq,
    NumberQuery,
    NumberReq,
    OpenReply,
    PlanQuery,
    PlanReply,
    SaveReply,
    SellerView,
    SendReply,
    SendReq,
    State,
    StateQuery,
)
from workspace import ops
from workspace.build import GenerateJob, build
from workspace.store import WorkspaceError, read
from workspace.views import gross_of, lines_view, summary, totals_view
from workspace.workspace import Workspace


def _text(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def _is_blank(line: FormLine) -> bool:
    return not any(s.strip() for s in (line.name, line.quantity, line.unit, line.net_price))


def _parse_line(line: FormLine) -> Line:
    name, unit = line.name.strip(), line.unit.strip()
    if not name:
        raise ValueError("no name")
    if not unit:
        raise ValueError("no unit")
    try:
        quantity = Quantity.parse(line.quantity)
    except ValueError as e:
        raise ValueError(f"quantity: {e}") from None
    try:
        price = Money.parse(line.net_price)
    except ValueError as e:
        raise ValueError(f"price: {e}") from None
    try:
        vat = Vat(line.vat)
    except ValueError as e:
        raise ValueError(f"VAT: {e}") from None
    return Line(name=name, quantity=quantity, unit=unit, net_price=price, vat=vat, pkwiu=_text(line.pkwiu))


def _parse_rate(rate: FormRate) -> ExchangeRate | None:
    if not any(s.strip() for s in (rate.rate, rate.table, rate.date)):
        return None
    try:
        day = date.fromisoformat(rate.date.strip())
    except ValueError:
        raise ValueError(f"exchange rate date '{rate.date.strip()}' is not YYYY-MM-DD") from None
    return ExchangeRate(rate=Rate.parse(rate.rate), table=rate.table.strip(), date=day)


class _Resolved(NamedTuple):
    invoice: Invoice
    problems: list[str]
    """Lines that did not parse, and a bad exchange rate: the rest of the form still previews."""
    rows: list[Line | None]
    """Per form row (blank and broken rows are None), so the page can show each row's net amount."""


def _resolve(ws: Workspace, form: Form) -> _Resolved:
    """Parses the lines (blank rows are skipped) and fills defaults like a JSON job would."""
    rows: list[Line | None] = []
    problems: list[str] = []
    for i, row in enumerate(form.lines, start=1):
        parsed = None
        if not _is_blank(row):
            try:
                parsed = _parse_line(row)
            except ValueError as e:
                problems.append(f"line {i}: {e}")
        rows.append(parsed)
    lines = [line for line in rows if line is not None]
    rate = None
    if form.exchange_rate is not None:
        try:
            rate = _parse_rate(form.exchange_rate)
        except ValueError as e:
            problems.append(str(e))
    draft = build(
        ws,
        GenerateJob(
            buyer=_text(form.buyer),
            language=form.language,
            number=_text(form.number),
            issue_date=form.issue_date,
            sale_date=form.sale_date,
            due_date=form.due_date,
            place=_text(form.place),
            currency=_text(form.currency),
            exchange_rate=rate,
            lines=lines,
            corrects=_text(form.corrects),
            reason=form.reason,
        ),
    )
    invoice = draft.invoice
    if invoice.currency == "PLN":
        invoice.exchange_rate = None
    _keep_buyer(ws, form, invoice)
    return _Resolved(invoice, problems, rows)


def _keep_buyer(ws: Workspace, form: Form, invoice: Invoice) -> None:
    """Editing with no buyer picked keeps the buyer exactly as saved, even one that is not (or no longer) in
    config. For a correction, the buyer before is still the original's."""
    if form.buyer is not None or form.replaces is None or not ws.exists(form.replaces):
        return
    kept = ws.find(form.replaces).invoice.buyer
    before = invoice.buyer  # what `build` chose: the default buyer, or the original's for a correction
    invoice.buyer = kept.model_copy(deep=True)
    if invoice.correction is not None:
        invoice.correction.buyer_before = before if kept != before else None


def state(ws: Workspace, _q: StateQuery) -> State:
    config = ws.config()
    try:
        default_buyer = config.buyer(None)[0]
    except ValueError:
        default_buyer = None
    return State(
        seller=SellerView(name=config.seller.name, nip=config.seller.nip),
        buyers=[
            BuyerView(key=key, name=b.name, nip=b.id_text(), currency=config.currency_for(key))
            for key, b in sorted(config.buyers.items())
        ],
        default_buyer=default_buyer,
        language=config.language,
        test_nip=config.test_nip,
        envs=[env.value for env in ws.envs],  # type: ignore[misc]  # the literal names
        tokens={env.value: ws.tokens.has_token(env) for env in ws.envs},
        config_path=str(ws.config_path),
        output_dir=str(config.output_path(ws.user_home)),
        config_problems=config.problems(),
        today=ws.today,
        invoices=[summary(s) for s in reversed(ws.invoices())],
        fetched=ops.fetched(ws),
    )


def draft(ws: Workspace, req: FormReq) -> DraftReply:
    invoice, line_errors, parsed = _resolve(ws, req.form)
    lang = invoice.language
    problems = validate.check(invoice, ws.today)
    last = None
    try:
        found = ws.find()
        last = LastInvoice(
            number=found.invoice.number, buyer=found.invoice.buyer.name, lines=found.invoice.lines
        )
    except WorkspaceError:
        pass
    return DraftReply(
        invoice=invoice,
        rows=[line.net().display(lang) if line else None for line in parsed],
        totals=totals_view(invoice),
        errors=[*line_errors, *problems.errors],
        warnings=problems.warnings,
        pdf_name=ws.pdf_path(invoice).name,
        exists=ws.exists(invoice.number),
        last=last,
    )


def draft_pdf(ws: Workspace, req: FormReq) -> bytes:
    return pdf.render(_resolve(ws, req.form).invoice)


def save(ws: Workspace, req: FormReq) -> SaveReply:
    """Validates, writes the PDF and keeps the invoice (same as `generate` in JSON mode)."""
    invoice, line_errors, _ = _resolve(ws, req.form)
    if line_errors:
        raise ValueError("\n".join(line_errors))
    if req.form.replaces != invoice.number and ws.exists(invoice.number):
        raise ValueError(
            f"invoice {invoice.number} already exists: open it and use Edit, or pick another number"
        )
    generated = ops.generate(ws, invoice)
    return SaveReply(pdf=str(generated.pdf), warnings=generated.warnings, invoice=summary(generated.stored))


def invoice(ws: Workspace, q: NumberQuery) -> InvoiceReply:
    stored = ws.find(q.number)
    inv = stored.invoice
    lang = inv.language
    problems = ops.validate_stored(ws, stored)
    correction = None
    if inv.correction is not None:
        c = inv.correction
        correction = CorrectionView(
            reason=c.reason,
            original=c.original,
            original_slug=slug(c.original.number),
            before=lines_view(c.before, lang),
            before_gross=gross_of(c.before, lang),
            after_gross=gross_of(inv.lines, lang),
            buyer_before=c.buyer_before.name if c.buyer_before else None,
        )
    corrections = [CorrectionRef(number=n, slug=slug(n)) for n in ops.corrections_of(ws, inv.number)]
    cannot_correct = None
    try:
        ops.original(ws, inv.number)
    except ValueError as e:
        cannot_correct = str(e)
    if cannot_correct is None and corrections:
        cannot_correct = f"already corrected by {corrections[0].number}"
    sent = {env.value: r for env in Env if (r := stored.sent(env)) is not None}
    return InvoiceReply(
        invoice=inv,
        summary=summary(stored),
        lines=lines_view(inv.lines, lang),
        totals=totals_view(inv),
        errors=problems.errors,
        warnings=problems.warnings,
        sent=sent,
        dir=str(stored.dir),
        pdf=str(ws.pdf_path(inv)),
        locked=any(env.value in sent or stored.pending(env) is not None for env in (Env.PROD, Env.DEMO)),
        correction=correction,
        corrections=corrections,
        cannot_correct=cannot_correct,
    )


def invoice_pdf(ws: Workspace, q: NumberQuery) -> bytes:
    return ops.current_pdf(ws.find(q.number))


def open_pdf(ws: Workspace, req: NumberReq) -> OpenReply:
    """Opens the PDF in the default viewer (Preview), writing it again if it was moved away."""
    path: Path = ops.ensure_pdf(ws, ws.find(req.number))
    ws.open_file(path)
    return OpenReply(pdf=str(path))


def plan(ws: Workspace, q: PlanQuery) -> PlanReply:
    """What a send would do and the exact text the user has to type to confirm it."""
    env = ws.require_env(Env(q.env))
    found = ops.plan_send(ws, ws.find(q.number), env)
    return PlanReply(summary=found.summary, confirm=found.confirmation)


def send(ws: Workspace, req: SendReq) -> SendReply:
    """Sends only when `confirm` matches the plan, exactly like the JSON `send` action."""
    env = ws.require_env(Env(req.env))
    stored = ws.find(req.number)
    log: list[str] = []
    try:
        record = ops.send_confirmed(ws, stored, env, req.confirm, log.append)
    except ops.NotConfirmed:
        raise
    except ValueError as e:
        if not log:
            raise
        raise ValueError("\n".join([*log, str(e)])) from None
    return SendReply(sent=record, log=log)


def nbp(ws: Workspace, req: NbpReq) -> NbpReply:
    """The NBP rate for `currency` from the last business day before `sale_date` (a public, read-only lookup)."""
    found = rate_before(ws.transport(), req.currency, req.sale_date)
    return NbpReply(rate=found.rate.display(Lang.PL), table=found.table, date=found.date)


def fetch(ws: Workspace, req: FetchReq) -> FetchReply:
    """Logs in and downloads the XML of invoices issued in the last `days` days."""
    env = ws.require_env(Env(req.env))
    found = ops.fetch(ws, env, req.days)
    return FetchReply(count=len(found), fetched=ops.fetched(ws))


def compare(ws: Workspace, q: CompareQuery) -> CompareReply:
    env = ws.require_env(Env(q.env))
    reference = ws.fetched_path(env, q.ksef_number)
    ours = ws.find(q.number)
    c = inspect.compare(ours.xml(), read(reference))

    def diffs(rows: list[tuple[str, str, str]]) -> list[Diff]:
        return [Diff(path=p, ours=a, reference=b) for p, a, b in rows]

    return CompareReply(
        ours=ours.invoice.number,
        reference=q.ksef_number,
        consistent=c.is_consistent,
        missing=c.missing,
        extra=c.extra,
        different=diffs(c.different),
        varying=diffs(c.varying),
    )
