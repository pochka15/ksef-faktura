"""`ksef run job.json`: one JSON action in, one JSON result out (stdout). Progress goes to stderr. This is the
interface for scripts and the Claude skill; see `tutorials/05-json-mode.md`. Actions and field names are the
Rust app's, unchanged."""

from __future__ import annotations

import json
import sys
from typing import Annotated, Any, Literal

from pydantic import Field, TypeAdapter, ValidationError

from faktura import validate
from faktura.env import Env
from faktura.model import Model
from ksef_api import rate_before
from workspace import ops
from workspace.build import GenerateJob, build
from workspace.store import describe
from workspace.views import summary
from workspace.workspace import Workspace


class Generate(GenerateJob):
    """Builds an invoice like the terminal editor does; `dry_run` only validates and previews."""

    action: Literal["generate"]


class List(Model):
    action: Literal["list"]


class Show(Model):
    action: Literal["show"]
    invoice: str | None = None


class Validate(Model):
    action: Literal["validate"]
    invoice: str | None = None


class Send(Model):
    """Without the right `confirm`, nothing is sent: the result carries the summary and what to confirm with.
    `env` is required: there is no default environment."""

    action: Literal["send"]
    invoice: str | None = None
    env: Env
    confirm: str | None = None


class Fetch(Model):
    action: Literal["fetch"]
    env: Env
    days: int | None = None


class Compare(Model):
    action: Literal["compare"]
    invoice: str | None = None
    reference: str | None = None


Job = Annotated[Generate | List | Show | Validate | Send | Fetch | Compare, Field(discriminator="action")]
_JOB: TypeAdapter[Job] = TypeAdapter(Job)


def parse(text: str) -> Job:
    try:
        return _JOB.validate_python(json.loads(text))
    except json.JSONDecodeError as e:
        raise ValueError(f"job JSON: {e}") from None
    except ValidationError as e:
        raise ValueError(f"job JSON: {describe(e)}") from None


def run(ws: Workspace, job: Job) -> dict[str, Any]:
    """Never raises for mistakes in the job or the data: they become `{"ok": false, "error": ...}`."""
    try:
        return _execute(ws, job)
    except ValueError as e:
        return {"ok": False, "error": str(e)}


def _log(message: str) -> None:
    print(message, file=sys.stderr)


def _execute(ws: Workspace, job: Job) -> dict[str, Any]:
    match job:
        case Generate():
            return _generate(ws, job)
        case List():
            return {"ok": True, "invoices": [_dump(summary(s)) for s in ws.invoices()]}
        case Show():
            stored = ws.find(job.invoice)
            return {
                "ok": True,
                "invoice": stored.invoice.model_dump(mode="json", exclude_none=True),
                "summary": _dump(summary(stored)),
            }
        case Validate():
            p = ops.validate_stored(ws, ws.find(job.invoice))
            return {"ok": p.is_ok, "errors": p.errors, "warnings": p.warnings}
        case Send():
            stored = ws.find(job.invoice)
            try:
                record = ops.send_confirmed(ws, stored, job.env, job.confirm, _log)
            except ops.NotConfirmed as e:
                return {
                    "ok": False,
                    "error": "not sent: confirmation missing or wrong",
                    "summary": e.plan.summary,
                    "confirm": e.plan.confirmation,
                }
            return {"ok": True, "env": job.env.value, "sent": record.model_dump(mode="json")}
        case Fetch():
            fetched = ops.fetch(ws, job.env, 90 if job.days is None else job.days)
            invoices = [
                {
                    "ksef_number": m.ksef_number,
                    "invoice_number": m.invoice_number,
                    "issue_date": m.issue_date.isoformat() if m.issue_date else None,
                    "buyer": m.buyer,
                    "gross": str(m.gross),
                    "file": str(path),
                }
                for m, path in fetched
            ]
            return {"ok": True, "env": job.env.value, "invoices": invoices}
        case Compare():
            ours, reference, c = ops.compare(ws, job.invoice, job.reference)
            return {
                "ok": True,
                "ours": ours,
                "reference": reference,
                "consistent": c.is_consistent,
                "missing": c.missing,
                "extra": c.extra,
                "different": c.different,
                "report": c.render(),
            }


def _dump(model: Model) -> dict[str, Any]:
    return model.model_dump(mode="json")


def _generate(ws: Workspace, job: Generate) -> dict[str, Any]:
    draft = build(ws, job)
    inv = draft.invoice
    if inv.currency != "PLN" and inv.exchange_rate is None:
        inv.exchange_rate = rate_before(ws.transport(), inv.currency, inv.sale_date)
    if job.dry_run:
        p = validate.check(inv, ws.today)
        return {
            "ok": p.is_ok,
            "dry_run": True,
            "errors": p.errors,
            "warnings": p.warnings,
            "preview": draft.preview(),
            "invoice": inv.model_dump(mode="json", exclude_none=True),
        }
    generated = ops.generate(ws, inv)
    return {
        "ok": True,
        "pdf": str(generated.pdf),
        "xml": str(generated.stored.xml_path),
        "warnings": generated.warnings,
        "summary": _dump(summary(generated.stored)),
    }
