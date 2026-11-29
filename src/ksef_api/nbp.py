"""NBP average exchange rates (table A) from api.nbp.pl, for invoices in a foreign currency: the rate of the
last business day before the sale date (art. 31a ustawy o VAT). Read-only and public; no login."""

from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal

from faktura.model import ExchangeRate
from faktura.money import Rate
from ksef_api.http import Request, Transport

API = "https://api.nbp.pl/api/exchangerates/rates/a"


def rate_before(http: Transport, currency: str, sale_date: date) -> ExchangeRate:
    """The newest table A rate published strictly before `sale_date`. Looks back two weeks (holidays)."""
    end = sale_date - timedelta(days=1)
    start = sale_date - timedelta(days=14)
    url = f"{API}/{currency.lower()}/{start}/{end}/?format=json"
    response = http.send(Request("GET", url))
    if response.status == 404:
        raise ValueError(
            f"NBP has no table A rate for {currency} between {start} and {end} (is the currency code right?)"
        )
    if not response.is_success():
        raise ValueError(f"NBP answered {response.status}: {response.body.strip()}")
    try:
        body = json.loads(response.body, parse_float=Decimal)
    except ValueError as e:
        raise ValueError(f"NBP response: {e}") from None
    rates = body.get("rates") if isinstance(body, dict) else None
    if not isinstance(rates, list) or not rates:
        raise ValueError("NBP response has no rates")
    newest = max(rates, key=lambda r: r.get("effectiveDate") or "")

    def field(name: str) -> str:
        value = newest.get(name)
        if not isinstance(value, str):
            raise ValueError(f"NBP response: no {name}")
        return value

    mid = newest.get("mid")
    if isinstance(mid, bool) or not isinstance(mid, int | Decimal):
        raise ValueError("NBP response: no mid rate")
    try:
        effective = date.fromisoformat(field("effectiveDate"))
    except ValueError as e:
        raise ValueError(f"NBP response date: {e}") from None
    return ExchangeRate(rate=Rate.parse(str(mid)), table=field("no"), date=effective)
