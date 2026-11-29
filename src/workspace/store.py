"""What is kept on disk for one invoice, and the small file helpers."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from pydantic import ValidationError

from faktura.env import Env
from faktura.model import Invoice, Model


class WorkspaceError(ValueError):
    pass


class SentRecord(Model):
    """`sent-<env>.json`: what KSeF answered."""

    ksef_number: str
    session_reference: str
    invoice_reference: str
    sent_at: datetime
    sent_number: str
    """Invoice number as sent (test sends add a suffix so they never collide)."""

    def to_json(self) -> str:
        return self.model_dump_json(indent=2) + "\n"


class PendingRecord(Model):
    """`pending-<env>.json`: an upload KSeF did not confirm in time. It may be issued; the next send checks it
    instead of uploading again."""

    session_reference: str
    invoice_reference: str
    sent_at: datetime
    sent_number: str

    def to_json(self) -> str:
        return self.model_dump_json(indent=2) + "\n"


@dataclass(frozen=True)
class Stored:
    dir: Path
    invoice: Invoice

    @property
    def xml_path(self) -> Path:
        return self.dir / "invoice.xml"

    def xml(self) -> str:
        return read(self.xml_path)

    def pending(self, env: Env) -> PendingRecord | None:
        return _record(self.dir / f"pending-{env.value}.json", PendingRecord, env)

    def sent(self, env: Env) -> SentRecord | None:
        """None only when there is no record. A record that does not load is an error, never "not sent":
        treating it as unsent would unlock the invoice and allow sending it twice."""
        return _record(self.dir / f"sent-{env.value}.json", SentRecord, env)


def _record[R: Model](path: Path, kind: type[R], env: Env) -> R | None:
    if not path.exists():
        return None
    try:
        return kind.model_validate_json(read(path))
    except ValidationError as e:
        raise WorkspaceError(
            f"{path}: {describe(e)} (this invoice went to KSeF {env.value}; fix the file, do not delete it)"
        ) from None


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as e:
        raise WorkspaceError(f"reading {path}: {e.strerror}") from None


def write(path: Path, data: str | bytes) -> bool:
    """Writes `data` unless the file already has exactly these bytes. True when it wrote."""
    raw = data.encode("utf-8") if isinstance(data, str) else data
    try:
        if path.exists() and path.read_bytes() == raw:
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    except OSError as e:
        raise WorkspaceError(f"writing {path}: {e.strerror}") from None
    return True


def load_invoice(path: Path) -> Invoice:
    try:
        return Invoice.model_validate_json(read(path))
    except ValidationError as e:
        raise WorkspaceError(f"{path}: {describe(e)}") from None


def describe(e: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" if err["loc"] else err["msg"]
        for err in e.errors()
    )


def is_ksef_number(text: str) -> bool:
    """A KSeF number is made of letters, digits and dashes: safe as a file name."""
    return re.fullmatch(r"[A-Za-z0-9-]+", text) is not None
