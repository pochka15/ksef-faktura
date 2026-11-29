"""What the API sends and accepts beyond the core's own types. Every reply is a pydantic model, so the OpenAPI
schema and the generated TypeScript types follow from these classes. Requests forbid unknown fields."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict

from faktura.i18n import Lang
from faktura.model import Invoice, Line, Original
from workspace.ops import FetchedView
from workspace.store import SentRecord
from workspace.views import LineView, Summary, TotalsView

EnvName = Literal["test", "demo", "prod"]


class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_serialization_defaults_required=True)


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ErrorReply(Reply):
    error: str


# -- state


class SellerView(Reply):
    name: str
    nip: str


class BuyerView(Reply):
    key: str
    name: str
    nip: str
    """The NIP, or the foreign tax id."""
    currency: str


class State(Reply):
    """Everything the page shows around the editor: who we are, buyers, invoices, fetched XML."""

    seller: SellerView
    buyers: list[BuyerView]
    default_buyer: str | None
    language: Lang
    test_nip: str | None
    envs: list[EnvName]
    """The KSeF environments this run offers: only prod unless started with `--test-envs`."""
    tokens: dict[str, bool]
    """Whether a token is stored, for each offered environment."""
    config_path: str
    output_dir: str
    config_problems: list[str]
    today: date
    invoices: list[Summary]
    """Newest first."""
    fetched: list[FetchedView]
    """Downloaded from KSeF, newest issue date first."""


class StateQuery(Request):
    pass


# -- the invoice form


class FormLine(Request):
    name: str = ""
    quantity: str = ""
    unit: str = ""
    net_price: str = ""
    vat: str = ""
    pkwiu: str | None = None


class FormRate(Request):
    """The exchange rate as typed: `4,3128`, `147/A/NBP/2026`, `2026-07-31`."""

    rate: str = ""
    table: str = ""
    date: str = ""


class Form(Request):
    """The invoice form. Empty fields are null and get the usual defaults; amounts are typed text."""

    buyer: str | None = None
    language: Lang | None = None
    number: str | None = None
    issue_date: date | None = None
    sale_date: date | None = None
    due_date: date | None = None
    place: str | None = None
    currency: str | None = None
    exchange_rate: FormRate | None = None
    """Ignored for PLN."""
    lines: list[FormLine] = []
    replaces: str | None = None
    """Number of the invoice being edited; saving under any other existing number is refused."""
    corrects: str | None = None
    """Makes this a correction of that invoice; `buyer` null = the original's."""
    reason: str | None = None


class FormReq(Request):
    form: Form


class LastInvoice(Reply):
    number: str
    buyer: str
    lines: list[Line]


class DraftReply(Reply):
    """Live preview of the form: resolved fields, totals as printed, and what would block saving."""

    invoice: Invoice
    rows: list[str | None]
    """Net amount per form row, null for blank or broken rows."""
    totals: TotalsView
    errors: list[str]
    warnings: list[str]
    pdf_name: str | None
    exists: bool
    """An invoice with this number is already stored."""
    last: LastInvoice | None


class SaveReply(Reply):
    pdf: str
    warnings: list[str]
    invoice: Summary


# -- one invoice


class NumberQuery(Request):
    number: str


class NumberReq(Request):
    number: str


class CorrectionView(Reply):
    reason: str
    original: Original
    original_slug: str
    before: list[LineView]
    before_gross: str
    after_gross: str
    buyer_before: str | None


class CorrectionRef(Reply):
    number: str
    slug: str


class InvoiceReply(Reply):
    """One invoice with its checks and where it was sent."""

    invoice: Invoice
    summary: Summary
    lines: list[LineView]
    totals: TotalsView
    errors: list[str]
    warnings: list[str]
    sent: dict[str, SentRecord]
    dir: str
    pdf: str
    locked: bool
    """Reached KSeF prod or demo: it can only be corrected."""
    correction: CorrectionView | None
    corrections: list[CorrectionRef]
    cannot_correct: str | None
    """Why "Correct" is not offered, if it is not."""


class OpenReply(Reply):
    pdf: str


# -- KSeF


class PlanQuery(Request):
    number: str
    env: EnvName


class PlanReply(Reply):
    summary: str
    confirm: str
    """The exact text to type to confirm: the invoice number on prod, `yes` elsewhere."""


class SendReq(Request):
    number: str
    env: EnvName
    confirm: str


class SendReply(Reply):
    sent: SentRecord
    log: list[str]


class NbpReq(Request):
    currency: str
    sale_date: date


class NbpReply(Reply):
    rate: str
    table: str
    date: date


class FetchReq(Request):
    env: EnvName
    days: int = 90


class FetchReply(Reply):
    count: int
    fetched: list[FetchedView]


class CompareQuery(Request):
    number: str
    env: EnvName
    ksef_number: str


class Diff(Reply):
    path: str
    ours: str
    reference: str


class CompareReply(Reply):
    ours: str
    reference: str
    consistent: bool
    missing: list[str]
    extra: list[str]
    different: list[Diff]
    varying: list[Diff]
