"""The operations behind the page, the terminal and JSON jobs: generate, validate, plan and send, fetch,
compare. Each takes the `Workspace` it works on and raises `ValueError` (with a message to show) on trouble."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from faktura import ids, inspect, pdf, validate
from faktura.env import Env
from faktura.model import Invoice, Model, Original, Party, Seller
from faktura.money import Money
from faktura.xml import fa3
from ksef_api import Client, InvoiceMeta, OutcomeUnknown, Rejected
from workspace.store import SentRecord, Stored, WorkspaceError, is_ksef_number, read, write
from workspace.workspace import Workspace


@dataclass
class Generated:
    stored: Stored
    pdf: Path
    warnings: list[str]


@dataclass
class SendPlan:
    summary: str
    confirmation: str
    """What the user has to type (or put in a JSON job's `confirm`) to go ahead."""


class NotConfirmed(ValueError):
    """`send` was asked without the exact confirmation; nothing was sent."""

    def __init__(self, plan: SendPlan) -> None:
        super().__init__(f"not sent: type '{plan.confirmation}' to confirm")
        self.plan = plan


class FetchedView(Model):
    env: str
    ksef_number: str
    number: str | None
    issue_date: str | None
    buyer: str | None
    gross: str | None


def generate(ws: Workspace, invoice: Invoice) -> Generated:
    """Validates (own rules + XSD), keeps the invoice and writes the PDF to the output folder. Nothing is
    written before everything checked out."""
    invoice = invoice.model_copy(update={"created_at": ws.clock()})
    problems = validate.check(invoice, ws.today)
    if not problems.is_ok:
        raise ValueError(problems.render())
    xml = fa3(invoice)
    validate.xsd(xml)
    pdf_bytes = pdf.render(invoice)
    stored = ws.save(invoice, xml)
    return Generated(stored, ws.write_pdf(invoice, pdf_bytes), problems.warnings)


def current_pdf(stored: Stored) -> bytes:
    """The PDF as it should look now: with the KSeF number once accepted by production."""
    sent = stored.sent(Env.PROD)
    return pdf.render(stored.invoice, sent.ksef_number if sent else None)


def ensure_pdf(ws: Workspace, stored: Stored) -> Path:
    """Writes the PDF again if it was moved or deleted from the output folder. Returns its path."""
    path = ws.pdf_path(stored.invoice)
    if not path.exists():
        write(path, current_pdf(stored))
    return path


def original(ws: Workspace, number: str) -> tuple[Stored, Original]:
    """Invoice `number` as a correction refers to it: it must be in KSeF (prod's number preferred) and not a
    correction itself."""
    stored = ws.find(number)
    inv = stored.invoice
    if inv.correction is not None:
        raise WorkspaceError(f"{inv.number} is itself a correction; correct the original invoice")
    sent = next((r for env in (Env.PROD, Env.DEMO, Env.TEST) if (r := stored.sent(env))), None)
    if sent is None:
        raise WorkspaceError(f"{inv.number} is not in KSeF yet: edit it instead of correcting it")
    return stored, Original(number=inv.number, issue_date=inv.issue_date, ksef_number=sent.ksef_number)


def corrections_of(ws: Workspace, number: str) -> list[str]:
    """Numbers of the stored corrections of invoice `number`."""
    return [
        s.invoice.number
        for s in ws.invoices()
        if s.invoice.correction is not None and s.invoice.correction.original.number == number
    ]


def validate_stored(ws: Workspace, stored: Stored) -> validate.Problems:
    """Own rules plus the official schema, on the XML exactly as stored."""
    problems = validate.check(stored.invoice, ws.today)
    try:
        validate.xsd(stored.xml())
    except ValueError as e:
        problems.errors.append(str(e))
    return problems


def xml_for(ws: Workspace, stored: Stored, env: Env) -> tuple[str, str]:
    """`(xml, number)` for `env`: unchanged for prod; with fake parties on the shared test environment. A
    correction refers to the original as `env` knows it (its test copy's number and KSeF number on test)."""
    inv = stored.invoice
    reference = _original_in(ws, inv, env)
    stale = reference is not None and inv.correction is not None and reference != inv.correction.original
    if env == Env.PROD and stale:
        assert inv.correction is not None
        raise WorkspaceError(
            f"{inv.number} refers to {inv.correction.original.number} by its KSeF number from another "
            "environment: open it, Edit and Save to refer to the prod one"
        )
    if env in (Env.PROD, Env.DEMO) and not stale:
        return stored.xml(), inv.number
    copy = (
        fake_copy(inv, ws.config().context_nip(env), ws.clock())
        if env == Env.TEST
        else inv.model_copy(deep=True)
    )
    if reference is not None and copy.correction is not None:
        copy.correction.original = reference
    return fa3(copy), copy.number


def _original_in(ws: Workspace, inv: Invoice, env: Env) -> Original | None:
    """For a correction: the original as KSeF `env` has it (its number there and its KSeF number)."""
    c = inv.correction
    if c is None:
        return None
    try:
        found = ws.find(c.original.number)
    except WorkspaceError:
        return c.original  # no longer kept here: only what the correction recorded
    sent = found.sent(env)
    if sent is None:
        raise WorkspaceError(
            f"{inv.number} corrects {c.original.number}, which is not in KSeF {env.value}: "
            f"send {c.original.number} there first"
        )
    return Original(number=sent.sent_number, issue_date=c.original.issue_date, ksef_number=sent.ksef_number)


def plan_send(ws: Workspace, stored: Stored, env: Env) -> SendPlan:
    """Everything that can be checked offline, and the confirmation the user has to give."""
    inv = stored.invoice
    if env != Env.TEST and (sent := stored.sent(env)) is not None:
        when = sent.sent_at.isoformat().replace("+00:00", "Z")
        raise WorkspaceError(
            f"{inv.number} was already sent to KSeF {env.value} as {sent.ksef_number} on {when}"
        )
    problems = validate_stored(ws, stored)
    if not problems.is_ok:
        raise WorkspaceError(f"not sending, fix these first:\n{problems.render()}")
    nip = ws.config().context_nip(env)
    xml, number = xml_for(ws, stored, env)
    validate.xsd(xml)
    t = inv.totals()
    lang = inv.language
    if (pending := stored.pending(env)) is not None:
        when = pending.sent_at.isoformat().replace("+00:00", "Z")
        return SendPlan(
            f"{inv.number} was uploaded to KSeF {env.value} on {when} but KSeF did not confirm it then.\n"
            f"  Sending now uploads nothing: it asks KSeF for that upload's result (invoice reference "
            f"{pending.invoice_reference}) and records it.",
            "yes" if env != Env.PROD else inv.number,
        )
    summary = [
        f"Send to KSeF {env.value.upper()} ({env.api_url}) as NIP {nip}:",
        f"  invoice {number}, issued {inv.issue_date}, buyer {inv.buyer.name} ({inv.buyer.id_text()}), "
        f"{t.gross.display(lang)} {inv.currency} gross",
        "  checks: FA(3) schema OK, NIPs, bank account, totals, dates",
    ]
    if inv.correction is not None:
        c = inv.correction
        verb, amount = ("refunds", abs(int(t.gross))) if int(t.gross) < 0 else ("adds", int(t.gross))
        summary.insert(
            2,
            f"  correction of {c.original.number} (KSeF {c.original.ksef_number}): {c.reason}; "
            f"{verb} {Money(amount).display(lang)} {inv.currency}",
        )
    summary += [f"  warning: {w}" for w in problems.warnings]
    match env:
        case Env.TEST:
            summary.append("  test environment: seller, buyer and bank replaced with fake data")
            confirmation = "yes"
        case Env.DEMO:
            confirmation = "yes"
        case Env.PROD:
            summary.append("  PRODUCTION: this legally issues the invoice and cannot be undone.")
            confirmation = inv.number
    return SendPlan("\n".join(summary), confirmation)


def send(ws: Workspace, stored: Stored, env: Env, log: Callable[[str], None]) -> SentRecord:
    """Call only after the user confirmed `plan_send`. Progress goes to `log`."""
    token = ws.tokens.token(env)
    nip = ws.config().context_nip(env)
    pending = stored.pending(env)
    xml, number = xml_for(ws, stored, env) if pending is None else ("", pending.sent_number)
    client = Client(ws.transport(), env)
    log(f"logging in to KSeF {env.value} as {nip}...")
    client.authenticate(nip, token)
    try:
        if pending is None:
            log(f"sending {number}...")
            sent = client.send_invoice(xml.encode("utf-8"))
        else:
            log(f"checking the earlier upload of {number}...")
            sent = client.resume(pending.session_reference, pending.invoice_reference)
    except OutcomeUnknown as e:
        ws.record_pending(stored, env, e.session_reference, e.invoice_reference, number)
        raise WorkspaceError(
            f"{e}\n{stored.invoice.number} may already be in KSeF {env.value}. Send it again later: that only "
            "asks KSeF for this upload's result, it does not upload a second copy."
        ) from None
    except Rejected:
        ws.clear_pending(stored, env)
        raise
    finally:
        client.logout()
    record = ws.record_sent(stored, env, sent, number, ws.clock())
    if sent.upo is None:
        log("note: KSeF had no UPO ready yet; it is visible in the KSeF web app")
    if env == Env.PROD:
        path = ws.write_pdf(stored.invoice, pdf.render(stored.invoice, sent.ksef_number))
        log(f"PDF updated with the KSeF number: {path}")
    return record


def send_confirmed(
    ws: Workspace, stored: Stored, env: Env, confirm: str | None, log: Callable[[str], None]
) -> SentRecord:
    """Sends only when `confirm` equals what `plan_send` asks for; otherwise raises `NotConfirmed`."""
    plan = plan_send(ws, stored, env)
    if (confirm or "").strip() != plan.confirmation:
        raise NotConfirmed(plan)
    return send(ws, stored, env, log)


def fetch(ws: Workspace, env: Env, days: int = 90) -> list[tuple[InvoiceMeta, Path]]:
    """Downloads the XML of invoices issued in the last `days` days (KSeF allows up to ~90 per query)."""
    token = ws.tokens.token(env)
    nip = ws.config().context_nip(env)
    to = ws.clock()
    start = to - timedelta(hours=max(1, min(days, 90)) * 24)
    client = Client(ws.transport(), env)
    client.authenticate(nip, token)
    try:
        out: list[tuple[InvoiceMeta, Path]] = []
        for meta in client.issued_invoices(start, to):
            if not is_ksef_number(meta.ksef_number):
                raise WorkspaceError(f"KSeF sent an unexpected invoice number '{meta.ksef_number}'")
            path = ws.fetched_dir(env) / f"{meta.ksef_number}.xml"
            if not path.exists():
                write(path, client.download(meta.ksef_number))
            out.append((meta, path))
        return out
    finally:
        client.logout()


def fetched(ws: Workspace) -> list[FetchedView]:
    """Downloaded invoices, newest issue date first, with the fields people recognise them by."""
    out: list[FetchedView] = []
    for env, path in ws.fetched_files():
        try:
            leaves = dict(inspect.leaves(read(path)))
        except ValueError:
            continue
        out.append(
            FetchedView(
                env=env.value,
                ksef_number=path.stem,
                number=leaves.get("Faktura/Fa/P_2"),
                issue_date=leaves.get("Faktura/Fa/P_1"),
                buyer=leaves.get("Faktura/Podmiot2/DaneIdentyfikacyjne/Nazwa"),
                gross=leaves.get("Faktura/Fa/P_15"),
            )
        )
    return sorted(out, key=lambda f: f.issue_date or "", reverse=True)


def compare(ws: Workspace, ours: str | None, reference: str | None) -> tuple[str, str, inspect.Comparison]:
    """Compares one of our invoices (default: latest; a `.xml` path works too) with a reference XML (default:
    the latest fetched). Returns `(ours label, reference path, comparison)`."""
    if ours is not None and ours.endswith(".xml"):
        label, ours_xml = ours, read(Path(ours))
    else:
        stored = ws.find(ours)
        label, ours_xml = stored.invoice.number, stored.xml()
    ref_path = Path(reference) if reference is not None else ws.latest_fetched()
    if ref_path is None:
        raise WorkspaceError(
            "nothing fetched yet: fetch from KSeF first (KSeF page, or the JSON fetch action), "
            "or pass a reference XML"
        )
    return label, str(ref_path), inspect.compare(ours_xml, read(ref_path))


def fake_copy(inv: Invoice, test_nip: str, at) -> Invoice:
    """Same invoice shape, but nobody's real data: the test environment is public and shared."""

    def fake(name: str, nip: str) -> Party:
        return Party(
            name=name,
            nip=nip,
            address_line1="ul. Testowa 1",
            address_line2="00-001 Warszawa",
            phone="500600700" if inv.seller.phone is not None else None,
        )

    if inv.buyer.is_polish:
        buyer = fake("Nabywca Testowy", "1111111111").model_copy(update={"phone": None})
    else:
        # A foreign buyer stays foreign (same country, same kind of id), so the XML keeps its structure.
        buyer = Party(
            name="Test Buyer Ltd",
            tax_id=f"{inv.buyer.country}123456789" if inv.buyer.tax_id is not None else None,
            address_line1="1 Test Street",
            address_line2="00000 Test City",
            country=inv.buyer.country,
        )
    seller = Seller(
        **fake("Sprzedawca Testowy", test_nip).model_dump(),
        # Keep the account's shape (IBAN with prefix or not), not its number.
        bank_account="PL61109010140000071219812874"
        if ids.compact_account(inv.seller.bank_account).startswith("PL")
        else "61109010140000071219812874",
        bank_name="Bank Testowy" if inv.seller.bank_name is not None else None,
        swift="TESTPLPW" if inv.seller.swift is not None else None,
    )
    copy = inv.model_copy(deep=True)
    copy.number = f"{inv.number}-T{int(at.timestamp())}"  # KSeF rejects a repeated number as a duplicate
    copy.seller = seller
    copy.buyer = buyer
    if copy.correction is not None and copy.correction.buyer_before is not None:
        copy.correction.buyer_before = buyer.model_copy(deep=True)
    return copy


__all__ = [
    "FetchedView",
    "Generated",
    "NotConfirmed",
    "SendPlan",
    "compare",
    "corrections_of",
    "current_pdf",
    "ensure_pdf",
    "fake_copy",
    "fetch",
    "fetched",
    "generate",
    "original",
    "plan_send",
    "send",
    "send_confirmed",
    "validate_stored",
    "xml_for",
]
