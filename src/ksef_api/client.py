"""The KSeF flows: token authentication, sending one invoice in an interactive session (with its UPO),
listing issued invoices and downloading their XML. Every call goes through a `Transport`."""

from __future__ import annotations

import contextlib
import json
import logging
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from pydantic import BaseModel, ConfigDict

from faktura.xml import FORM_VALUE, SCHEMA_VERSION, SYSTEM_CODE
from ksef_api import crypto
from ksef_api.env import Env, api_url
from ksef_api.http import Request, Response, Transport

log = logging.getLogger(__name__)

POLL_ATTEMPTS = 90


class Sent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ksef_number: str
    session_reference: str
    invoice_reference: str
    upo: str | None = None  # the official receipt for this invoice; None if KSeF had not produced it yet


class Rejected(ValueError):
    """KSeF answered that it did not accept the invoice: nothing was issued."""


class OutcomeUnknown(ValueError):
    """The invoice was uploaded but KSeF did not say (in time) whether it accepted it. It may still be issued:
    never send it again blindly, check this upload with `Client.resume` instead."""

    def __init__(self, message: str, session_reference: str, invoice_reference: str) -> None:
        super().__init__(message)
        self.session_reference = session_reference
        self.invoice_reference = invoice_reference


class InvoiceMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ksef_number: str
    invoice_number: str
    issue_date: date | None  # None when KSeF sent none
    buyer: str
    gross: Decimal


class Client:
    def __init__(
        self,
        http: Transport,
        env: Env,
        *,
        pause: Callable[[float], None] = time.sleep,
    ) -> None:
        """`pause(seconds)` waits between status polls; tests pass a no-op."""
        self.http = http
        self.env = env
        self.access_token: str | None = None
        self._pause = pause

    def authenticate(self, nip: str, ksef_token: str) -> None:
        """Token login for the given NIP context; on success later calls are authorised."""
        key, key_id = self._public_key("KsefTokenEncryption")
        challenge = _parse(self._call("POST", "/auth/challenge"), "auth challenge")
        timestamp = challenge.get("timestampMs")
        if not isinstance(timestamp, int) or isinstance(timestamp, bool):
            raise ValueError("auth challenge: no timestampMs")
        secret = f"{ksef_token.strip()}|{timestamp}"
        body = {
            "challenge": challenge.get("challenge"),
            "contextIdentifier": {"type": "Nip", "value": nip},
            "encryptedToken": crypto.b64(crypto.rsa_encrypt(key, secret.encode())),
            "publicKeyId": key_id,
        }
        init = _parse(self._call("POST", "/auth/ksef-token", None, body), "token authentication")
        reference = _text(init.get("referenceNumber"), "authentication reference")
        auth_token = _text(_get(init, "authenticationToken", "token"), "authentication token")

        status = self._poll(f"/auth/{reference}", auth_token, (100,))
        if _get(status, "status", "code") != 200:
            raise ValueError(f"KSeF refused the login: {_describe_status(status.get('status'))}")
        tokens = _parse(self._call("POST", "/auth/token/redeem", auth_token), "token redeem")
        self.access_token = _text(_get(tokens, "accessToken", "token"), "access token")

    def logout(self) -> None:
        """Ends this login on KSeF's side so the refresh token cannot be reused. Best effort."""
        token, self.access_token = self.access_token, None
        if token is not None:
            with contextlib.suppress(ValueError):
                self._call("DELETE", "/auth/sessions/current", token)

    def send_invoice(self, invoice_xml: bytes) -> Sent:
        """Opens an interactive session, sends one FA(3) invoice, waits for its KSeF number, closes the
        session and fetches the UPO. The session is closed even when the invoice is rejected."""
        access = self._access()
        key, key_id = self._public_key("SymmetricKeyEncryption")
        aes_key, iv = crypto.random_bytes(32), crypto.random_bytes(16)
        open_body = {
            "formCode": {"systemCode": SYSTEM_CODE, "schemaVersion": SCHEMA_VERSION, "value": FORM_VALUE},
            "encryption": {
                "encryptedSymmetricKey": crypto.b64(crypto.rsa_encrypt(key, aes_key)),
                "initializationVector": crypto.b64(iv),
                "publicKeyId": key_id,
            },
        }
        session = _parse(self._call("POST", "/sessions/online", access, open_body), "open session")
        session_ref = _text(session.get("referenceNumber"), "session reference")
        failure: ValueError | None = None
        result: tuple[str, str] | None = None
        try:
            result = self._send_in_session(access, session_ref, aes_key, iv, invoice_xml)
        except ValueError as e:
            failure = e
        close_error: ValueError | None = None
        try:
            closed = self._call("POST", f"/sessions/online/{session_ref}/close", access)
            _expect_success(closed, "close session")
        except ValueError as e:
            close_error = e
        if failure is not None or result is None:
            raise failure or ValueError("send invoice failed")
        if close_error is not None:
            log.warning("%s (the invoice itself was accepted)", close_error)
        invoice_ref, ksef_number = result
        upo = self._fetch_upo(access, session_ref, ksef_number)
        return Sent(
            ksef_number=ksef_number, session_reference=session_ref, invoice_reference=invoice_ref, upo=upo
        )

    def _send_in_session(
        self, access: str, session_ref: str, aes_key: bytes, iv: bytes, invoice_xml: bytes
    ) -> tuple[str, str]:
        encrypted = crypto.aes_encrypt(aes_key, iv, invoice_xml)
        body = {
            "invoiceHash": crypto.sha256_b64(invoice_xml),
            "invoiceSize": len(invoice_xml),
            "encryptedInvoiceHash": crypto.sha256_b64(encrypted),
            "encryptedInvoiceSize": len(encrypted),
            "encryptedInvoiceContent": crypto.b64(encrypted),
        }
        sent = _parse(
            self._call("POST", f"/sessions/online/{session_ref}/invoices", access, body), "send invoice"
        )
        invoice_ref = _text(sent.get("referenceNumber"), "invoice reference")
        return invoice_ref, self._outcome(access, session_ref, invoice_ref)

    def _outcome(self, access: str, session_ref: str, invoice_ref: str) -> str:
        """The KSeF number of an uploaded invoice. `Rejected` when KSeF refused it; `OutcomeUnknown` when it
        could not tell (still processing, network trouble): the invoice may then still be issued."""
        try:
            status = self._poll(f"/sessions/{session_ref}/invoices/{invoice_ref}", access, (100, 150))
            code = _get(status, "status", "code")
            if code == 200:
                return _text(status.get("ksefNumber"), "KSeF number")
        except ValueError as e:
            raise OutcomeUnknown(
                f"the invoice was uploaded but KSeF did not confirm it: {e}", session_ref, invoice_ref
            ) from None
        raise Rejected(f"KSeF rejected the invoice: {_describe_status(status.get('status'))}")

    def resume(self, session_reference: str, invoice_reference: str) -> Sent:
        """The result of an earlier upload that ended in `OutcomeUnknown`: its KSeF number and UPO once KSeF
        accepted it. Uploads nothing."""
        access = self._access()
        ksef_number = self._outcome(access, session_reference, invoice_reference)
        return Sent(
            ksef_number=ksef_number,
            session_reference=session_reference,
            invoice_reference=invoice_reference,
            upo=self._fetch_upo(access, session_reference, ksef_number),
        )

    def _fetch_upo(self, access: str, session_ref: str, ksef_number: str) -> str | None:
        path = f"/sessions/{session_ref}/invoices/ksef/{ksef_number}/upo"
        for attempt in range(5):
            if attempt > 0:
                self._pause(2.0)
            try:
                response = self._call("GET", path, access)
            except ValueError:
                continue
            if response.is_success():
                return response.body
        return None

    def issued_invoices(self, from_: datetime, to: datetime) -> list[InvoiceMeta]:
        """Invoices this NIP issued (`Subject1`) with an issue date in the range, newest first."""
        access = self._access()
        out: list[InvoiceMeta] = []
        page = 0
        while True:
            body = {
                "subjectType": "Subject1",
                "dateRange": {"dateType": "Issue", "from": _utc(from_), "to": _utc(to)},
            }
            path = f"/invoices/query/metadata?sortOrder=Desc&pageSize=100&pageOffset={page}"
            response = _parse(self._call("POST", path, access, body), "list invoices", decimals=True)
            for meta in _list(response.get("invoices")):
                out.append(_invoice_meta(meta))
            if response.get("hasMore") is not True:
                break
            page += 1
        return out

    def download(self, ksef_number: str) -> str:
        response = self._call("GET", f"/invoices/ksef/{ksef_number}", self._access())
        return _expect_success(response, f"download {ksef_number}").body

    def _access(self) -> str:
        if self.access_token is None:
            raise ValueError("not authenticated")
        return self.access_token

    def _public_key(self, usage: str) -> tuple[RSAPublicKey, str]:
        """The Ministry key for `usage`, as (key, publicKeyId). Picked fresh each time: KSeF rotates them."""
        certs = _parse(self._call("GET", "/security/public-key-certificates"), "public keys", top_list=True)
        best: dict[str, Any] | None = None
        for c in _list(certs):
            if not isinstance(c, dict) or usage not in _list(c.get("usage")):
                continue
            if best is None or str(c.get("validFrom") or "") >= str(best.get("validFrom") or ""):
                best = c
        if best is None:
            raise ValueError(f"KSeF published no {usage} key")
        key = crypto.public_key_from_certificate(_text(best.get("certificate"), "certificate"))
        return key, _text(best.get("publicKeyId"), "publicKeyId")

    def _poll(self, path: str, bearer: str | None, pending: tuple[int, ...]) -> dict[str, Any]:
        """Repeats a GET while `status.code` is one of `pending`."""
        for attempt in range(POLL_ATTEMPTS):
            if attempt > 0:
                self._pause(1.0)
            status = _parse(self._call("GET", path, bearer), "status")
            code = _get(status, "status", "code")
            if (code if isinstance(code, int) else 0) not in pending:
                return status
        raise ValueError(f"KSeF still processing after {POLL_ATTEMPTS} checks ({path}); try again later")

    def _call(self, method: str, path: str, bearer: str | None = None, body: Any = None) -> Response:
        return self.http.send(Request(method, f"{api_url(self.env)}{path}", bearer, body))


def _utc(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _invoice_meta(meta: Any) -> InvoiceMeta:
    if not isinstance(meta, dict):
        raise ValueError("list invoices: unexpected response (invoice is not an object)")
    gross = meta.get("grossAmount")
    issued = meta.get("issueDate")
    buyer = meta.get("buyer")
    try:
        issue_date = date.fromisoformat(issued[:10]) if isinstance(issued, str) and issued else None
    except ValueError:
        issue_date = None
    return InvoiceMeta(
        ksef_number=_text(meta.get("ksefNumber"), "ksefNumber"),
        invoice_number=number if isinstance(number := meta.get("invoiceNumber"), str) else "",
        issue_date=issue_date,
        buyer=buyer.get("name", "") if isinstance(buyer, dict) and isinstance(buyer.get("name"), str) else "",
        gross=Decimal(str(gross))
        if isinstance(gross, int | Decimal) and not isinstance(gross, bool)
        else Decimal(0),
    )


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _get(value: Any, *keys: str) -> Any:
    for key in keys:
        value = value.get(key) if isinstance(value, dict) else None
    return value


def _expect_success(response: Response, what: str) -> Response:
    if response.is_success():
        return response
    raise ValueError(f"{what}: HTTP {response.status} {_describe_error(response.body)}")


def _parse(response: Response, what: str, *, decimals: bool = False, top_list: bool = False) -> Any:
    _expect_success(response, what)
    try:
        value = json.loads(response.body, parse_float=Decimal) if decimals else json.loads(response.body)
    except ValueError as e:
        raise ValueError(f"{what}: unexpected response ({e})") from None
    if not top_list and not isinstance(value, dict):
        raise ValueError(f"{what}: unexpected response (not a JSON object)")
    return value


def _text(value: Any, what: str) -> str:
    if isinstance(value, str):
        return value
    raise ValueError(f"KSeF response has no {what}")


def _show(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _describe_status(status: Any) -> str:
    """`{code, description, details}` -> `450 Błąd weryfikacji semantyki (detail; detail)`."""
    status = status if isinstance(status, dict) else {}
    description = status.get("description")
    out = f"{_show(status.get('code'))} {description if isinstance(description, str) else ''}"
    details = [d for d in _list(status.get("details")) if isinstance(d, str)]
    if details:
        out += f" ({'; '.join(details)})"
    ext = status.get("extensions")
    if isinstance(ext, dict):
        out += f" [{', '.join(f'{k}={_show(v)}' for k, v in ext.items())}]"
    return out


def _describe_error(body: str) -> str:
    """KSeF errors come as `{"exception": {"exceptionDetailList": [...]}}` or RFC 7807 problem details."""
    try:
        data = json.loads(body)
    except ValueError:
        return body[:300]
    listing = _get(data, "exception", "exceptionDetailList")
    if isinstance(listing, list):
        parts = []
        for d in listing:
            d = d if isinstance(d, dict) else {}
            details = [x for x in _list(d.get("details")) if isinstance(x, str)]
            desc = d.get("exceptionDescription")
            parts.append(
                f"{_show(d.get('exceptionCode'))} {desc if isinstance(desc, str) else ''} {'; '.join(details)}".strip()
            )
        return " | ".join(parts)
    title = _get(data, "title")
    detail = _get(data, "detail")
    text = f"{title if isinstance(title, str) else ''} {detail if isinstance(detail, str) else ''}".strip()
    return text or body[:300]
