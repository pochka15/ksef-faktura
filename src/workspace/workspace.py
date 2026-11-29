"""The only code that touches the disk. Everything under one data folder (`~/.config/ksef`, or `$KSEF_HOME`):

    config.json                          seller, buyers, defaults (edited by hand)
    invoices/<1-09-2026>/invoice.json    the invoice as generated: source of truth for re-renders and sends
    invoices/<1-09-2026>/invoice.xml     FA(3) XML exactly as it would be sent
    invoices/<1-09-2026>/sent-<env>.json, upo-<env>.xml    after a send
    fetched/<env>/<ksef-number>.xml      invoices downloaded from KSeF, for `compare`

Same layout as the Rust app. Writes only files whose bytes change, and only after the result loads. The clock,
the transport, the token store and the "open a file" action are injectable, so tests touch no network, no
Keychain and no real folder.
"""

from __future__ import annotations

import os
import random
import subprocess
from collections.abc import Callable, Sequence
from datetime import date, datetime
from pathlib import Path

from faktura import ids
from faktura.config import Config, ConfigError
from faktura.env import Env
from faktura.model import Invoice, Line, number_for, slug
from faktura.model import now as utc_now
from ksef_api import Request, Response, Sent, Transport, TransportError, UrllibTransport
from workspace.keychain import MacKeychain, TokenStore
from workspace.store import (
    PendingRecord,
    SentRecord,
    Stored,
    WorkspaceError,
    is_ksef_number,
    load_invoice,
    write,
)


def default_home() -> Path:
    found = os.environ.get("KSEF_HOME")
    return Path(found) if found else Path.home() / ".config" / "ksef"


class OfflineTransport:
    """`KSEF_OFFLINE=1`: a scratch server that must not reach KSeF or NBP, whatever is clicked."""

    def send(self, request: Request) -> Response:
        raise TransportError(f"offline mode (KSEF_OFFLINE=1): not calling {request.method} {request.url}")


def _default_transport() -> Transport:
    return OfflineTransport() if os.environ.get("KSEF_OFFLINE") == "1" else UrllibTransport()


def _open_file(path: Path) -> None:
    try:
        subprocess.run(["open", str(path)], check=False)
    except OSError as e:
        raise WorkspaceError(f"open: {e}") from None


class Workspace:
    def __init__(
        self,
        home: str | Path | None = None,
        *,
        user_home: str | Path | None = None,
        today: date | Callable[[], date] | None = None,
        clock: Callable[[], datetime] = utc_now,
        transport: Callable[[], Transport] = _default_transport,
        tokens: TokenStore | None = None,
        opener: Callable[[Path], None] | None = None,
        envs: Sequence[Env] = tuple(Env),
        cache_invoices: bool = False,
    ) -> None:
        """`home`: the data folder. `user_home`: what `~` in `output_dir` means. `today`: a date or a function
        (default: the local date); `clock`: the moment stamped on invoices and sends; `transport`: makes the
        HTTP transport for KSeF and NBP; `envs`: the KSeF environments in use (the page offers only some).
        `cache_invoices`: load the stored invoices once and reuse them until `save`; only for a short-lived
        workspace (the server makes one per request), since files changed by others are then not seen."""
        self.home = Path(home) if home is not None else default_home()
        self.user_home = Path(user_home) if user_home is not None else Path.home()
        self._today = today
        self.clock = clock
        self.transport = transport
        self.tokens: TokenStore = tokens if tokens is not None else MacKeychain()
        self.opener = opener or _open_file
        self.envs: tuple[Env, ...] = tuple(envs)
        self._cache_invoices = cache_invoices
        self._invoices: list[Stored] | None = None

    # -- time and environments

    @property
    def today(self) -> date:
        if self._today is None:
            return date.today()
        return self._today() if callable(self._today) else self._today

    def require_env(self, env: Env) -> Env:
        if env not in self.envs:
            raise ValueError(f"KSeF {env.value} is off: start with `ksef --test-envs` to use it")
        return env

    # -- config

    @property
    def config_path(self) -> Path:
        return self.home / "config.json"

    def config(self) -> Config:
        """Loaded fresh each time, so edits in the terminal show up on the next call. Smart quotes that
        TextEdit put in are repaired in the file."""
        try:
            text = self.config_path.read_text(encoding="utf-8")
        except OSError as e:
            raise ConfigError(
                f"no config at {self.config_path} ({e.strerror}); run `ksef config` to create it"
            ) from None
        config, repaired = Config.parse(text)
        if repaired is not None:
            write(self.config_path, repaired)
        return config

    def save_config(self, config: Config) -> None:
        write(self.config_path, config.to_json())

    def ensure_test_nip(self) -> str:
        """Creates `test_nip` in config.json if missing. Returns it."""
        config = self.config()
        if config.test_nip is not None:
            return config.test_nip
        config.test_nip = ids.random_nip(lambda: random.getrandbits(32))
        self.save_config(config)
        return config.test_nip

    # -- invoices

    @property
    def invoices_dir(self) -> Path:
        return self.home / "invoices"

    def fetched_dir(self, env: Env) -> Path:
        return self.home / "fetched" / env.value

    def invoice_dirs(self) -> list[Path]:
        if not self.invoices_dir.is_dir():
            return []
        return sorted(p for p in self.invoices_dir.iterdir() if (p / "invoice.json").exists())

    def invoices(self) -> list[Stored]:
        """Every stored invoice, oldest first. One that does not load is an error naming its file."""
        if self._invoices is not None:
            return list(self._invoices)
        out = [Stored(p, load_invoice(p / "invoice.json")) for p in self.invoice_dirs()]
        out.sort(key=lambda s: (s.invoice.issue_date, s.invoice.created_at))
        if self._cache_invoices:
            self._invoices = out
        return list(out)

    def find(self, number: str | None = None) -> Stored:
        """By number (`1/09/2026` or `1-09-2026`), or the latest when None."""
        everything = self.invoices()
        if number is None:
            if not everything:
                raise WorkspaceError("no invoices yet")
            return everything[-1]
        wanted = number.strip()
        for s in everything:
            if s.invoice.number == wanted or s.invoice.slug() == slug(number):
                return s
        raise WorkspaceError(f"no invoice '{number}'")

    def exists(self, number: str) -> bool:
        try:
            self.find(number)
        except WorkspaceError:
            return False
        return True

    def next_number(self, issue_date: date) -> str:
        """Next `{n}/{mm}/{yyyy}` for the month of `issue_date` (the draft's numbering)."""
        taken = {s.invoice.number for s in self.invoices()}
        n = 1
        while number_for(n, issue_date) in taken:
            n += 1
        return number_for(n, issue_date)

    def last_lines(self) -> tuple[str, list[Line]] | None:
        try:
            last = self.find()
        except WorkspaceError:
            return None
        return last.invoice.number, last.invoice.lines

    def check_unlocked(self, invoice: Invoice) -> None:
        """An invoice that reached KSeF prod or demo is never changed: issue a correction instead."""
        existing = Stored(self.invoices_dir / invoice.slug(), invoice)
        for env in (Env.PROD, Env.DEMO):
            sent = existing.sent(env)
            if sent is not None:
                raise WorkspaceError(
                    f"{invoice.number} is already in KSeF {env.value} as {sent.ksef_number}; "
                    "issue a correction instead of changing it"
                )
            if existing.pending(env) is not None:
                raise WorkspaceError(
                    f"{invoice.number} was uploaded to KSeF {env.value} without a confirmation; "
                    "send it again to check the result before changing it"
                )

    def save(self, invoice: Invoice, xml: str) -> Stored:
        """Writes `invoice.json` + `invoice.xml`. Regenerating is fine until it reached KSeF demo/prod; it
        forgets test sends."""
        self.check_unlocked(invoice)
        self._invoices = None
        stored = Stored(self.invoices_dir / invoice.slug(), invoice)
        for stale in ("sent-test.json", "upo-test.xml", "pending-test.json"):
            (stored.dir / stale).unlink(missing_ok=True)
        write(stored.dir / "invoice.json", invoice.to_json())
        write(stored.xml_path, xml)
        return stored

    def record_sent(self, stored: Stored, env: Env, sent: Sent, sent_number: str, at: datetime) -> SentRecord:
        record = SentRecord(
            ksef_number=sent.ksef_number,
            session_reference=sent.session_reference,
            invoice_reference=sent.invoice_reference,
            sent_at=at,
            sent_number=sent_number,
        )
        write(stored.dir / f"sent-{env.value}.json", record.to_json())
        if sent.upo is not None:
            write(stored.dir / f"upo-{env.value}.xml", sent.upo)
        self.clear_pending(stored, env)
        return record

    def record_pending(
        self, stored: Stored, env: Env, session_reference: str, invoice_reference: str, sent_number: str
    ) -> PendingRecord:
        record = PendingRecord(
            session_reference=session_reference,
            invoice_reference=invoice_reference,
            sent_at=self.clock(),
            sent_number=sent_number,
        )
        write(stored.dir / f"pending-{env.value}.json", record.to_json())
        return record

    def clear_pending(self, stored: Stored, env: Env) -> None:
        (stored.dir / f"pending-{env.value}.json").unlink(missing_ok=True)

    # -- PDFs

    def pdf_path(self, invoice: Invoice) -> Path:
        """`~/Desktop/Faktura 1-09-2026.pdf`"""
        folder = Path(self.config().output_path(self.user_home))
        return folder / f"{invoice.language.file_word} {invoice.slug()}.pdf"

    def write_pdf(self, invoice: Invoice, data: bytes) -> Path:
        path = self.pdf_path(invoice)
        write(path, data)
        return path

    # -- fetched invoices

    def fetched_path(self, env: Env, ksef_number: str) -> Path:
        """A downloaded XML by environment and KSeF number; nothing outside `fetched/` can be named."""
        if not is_ksef_number(ksef_number):
            raise WorkspaceError(f"not a KSeF number: '{ksef_number}'")
        path = self.fetched_dir(env) / f"{ksef_number}.xml"
        if not path.exists():
            raise WorkspaceError(f"{ksef_number} has not been fetched from KSeF {env.value}")
        return path

    def fetched_files(self) -> list[tuple[Env, Path]]:
        return [
            (env, p)
            for env in Env
            if self.fetched_dir(env).is_dir()
            for p in sorted(self.fetched_dir(env).glob("*.xml"))
        ]

    def latest_fetched(self) -> Path | None:
        """Most recently downloaded invoice XML of any environment."""
        files = [p for _, p in self.fetched_files()]
        return max(files, key=lambda p: p.stat().st_mtime, default=None)

    def open_file(self, path: Path) -> None:
        self.opener(path)
