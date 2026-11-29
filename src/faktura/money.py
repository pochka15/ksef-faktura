"""Exact amounts, quantities and VAT rates. No floats: money is grosze, quantities are thousandths, rates are
millionths. They are `int` subclasses that read and write text (`"100.00"`), so JSON files stay human-sized."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import GetCoreSchemaHandler, GetJsonSchemaHandler
from pydantic_core import core_schema

from faktura.i18n import Lang


def round_div(value: int, divisor: int) -> int:
    """Integer division rounding half away from zero."""
    half = divisor // 2
    return (value + half) // divisor if value >= 0 else -((-value + half) // divisor)


def parse_scaled(text: str, places: int) -> int:
    """`100`, `100.5`, `100,50`, `1 234,56` -> an integer scaled by 10**places. Raises ValueError."""
    cleaned = "".join("." if c == "," else c for c in text.strip() if c not in "  _")
    whole, _, fraction = cleaned.partition(".")
    if not whole and not fraction:
        raise ValueError("empty")
    if not (whole + fraction).isascii() or not (whole + fraction).isdigit():
        raise ValueError("use digits and one decimal separator")
    if len(fraction) > places:
        raise ValueError(f"at most {places} decimal places")
    return int(whole or "0") * 10**places + int(fraction.ljust(places, "0") or "0")


def format_scaled(value: int, places: int, group: str = "", decimal: str = ".") -> str:
    scale = 10**places
    sign = "-" if value < 0 else ""
    value = abs(value)
    digits = str(value // scale)
    whole = ""
    for i, c in enumerate(digits):
        if i > 0 and (len(digits) - i) % 3 == 0:
            whole += group
        whole += c
    return f"{sign}{whole}{decimal}{value % scale:0{places}d}"


def trim_zeros(text: str) -> str:
    return text.rstrip("0").rstrip(".") if "." in text else text


class _Scaled(int):
    """An int that is parsed from and printed as decimal text (JSON number or string both load)."""

    PLACES = 2
    WHAT = "an amount"

    @classmethod
    def parse(cls, text: str):
        try:
            return cls(parse_scaled(text, cls.PLACES))
        except ValueError as e:
            raise ValueError(f"'{text}' is not {cls.WHAT}: {e}") from None

    @classmethod
    def _load(cls, value: Any):
        if isinstance(value, cls):
            return value
        if isinstance(value, bool) or not isinstance(value, str | int | float):
            raise ValueError(f"expected {cls.WHAT} as text, got {value!r}")
        return cls.parse(str(value))

    def xml(self) -> str:
        return format_scaled(int(self), self.PLACES)

    @classmethod
    def __get_pydantic_core_schema__(cls, source: Any, handler: GetCoreSchemaHandler):
        return core_schema.no_info_plain_validator_function(
            cls._load, serialization=core_schema.plain_serializer_function_ser_schema(lambda v: v.xml())
        )

    @classmethod
    def __get_pydantic_json_schema__(cls, _schema, handler: GetJsonSchemaHandler):
        return {"type": "string"}


class Money(_Scaled):
    """An amount in grosze (1/100 PLN)."""

    def display(self, lang: Lang) -> str:
        """`16 800,00` in Polish, `16,800.00` in English."""
        return (
            format_scaled(int(self), 2, " ", ",")
            if lang == Lang.PL
            else format_scaled(int(self), 2, ",", ".")
        )

    def __add__(self, other):  # type: ignore[override]
        return Money(int(self) + int(other))

    def __sub__(self, other):  # type: ignore[override]
        return Money(int(self) - int(other))

    def __neg__(self):
        return Money(-int(self))


class Quantity(_Scaled):
    """A quantity in thousandths (`168` hours is 168_000)."""

    PLACES = 3
    WHAT = "a quantity"

    @classmethod
    def parse(cls, text: str):
        q = super().parse(text)
        if q == 0:
            raise ValueError("quantity must be more than 0")
        return q

    def xml(self) -> str:
        """Shortest form: `168`, `7.5`."""
        return trim_zeros(format_scaled(int(self), 3))

    def display(self, lang: Lang) -> str:
        return self.xml().replace(".", ",") if lang == Lang.PL else self.xml()

    def times(self, price: Money) -> Money:
        """Net value of this many units at `price`, rounded half up to the grosz."""
        return Money(round_div(int(self) * int(price), 1000))


class Rate(_Scaled):
    """An exchange rate with up to 6 decimals (FA(3) `KursWaluty`), as millionths."""

    PLACES = 6
    WHAT = "an exchange rate"

    @classmethod
    def parse(cls, text: str):
        r = super().parse(text)
        if r == 0:
            raise ValueError("exchange rate must be more than 0")
        return r

    def xml(self) -> str:
        """Shortest form with a dot: `4.3128`."""
        return trim_zeros(format_scaled(int(self), 6))

    def display(self, lang: Lang) -> str:
        return self.xml().replace(".", ",") if lang == Lang.PL else self.xml()

    def to_pln(self, amount: Money) -> Money:
        return Money(round_div(int(amount) * int(self), 1_000_000))


class Vat(StrEnum):
    """The VAT rates this app issues. Values are FA(3) `P_12`. Declaration order = order of the `P_13_x` sums."""

    R23 = "23"
    R8 = "8"
    R5 = "5"
    NP_I = "np I"  # not subject to Polish VAT, place of supply abroad (art. 28b)
    NP_II = "np II"  # services to an EU business taxed by the buyer (art. 100 ust. 1 pkt 4)

    @classmethod
    def _missing_(cls, value):
        key = "".join(str(value).strip().rstrip("%").lower().split())
        found = {"23": cls.R23, "8": cls.R8, "5": cls.R5, "npi": cls.NP_I, "npii": cls.NP_II}.get(key)
        if found is None:
            raise ValueError(f"VAT rate '{value}' not supported (use 23, 8, 5, np I or np II)")
        return found

    @property
    def percent(self) -> int:
        return int(self.value) if self.is_taxed else 0

    @property
    def code(self) -> str:
        return self.value

    @property
    def label(self) -> str:
        """As printed on the PDF: `23%`, `np`."""
        return f"{self.value}%" if self.is_taxed else "np"

    @property
    def is_taxed(self) -> bool:
        return self not in (Vat.NP_I, Vat.NP_II)

    @property
    def fields(self) -> tuple[str, str | None]:
        """FA(3) field summing net sales at this rate, and the one summing its VAT (none for np)."""
        return {
            Vat.R23: ("P_13_1", "P_14_1"),
            Vat.R8: ("P_13_2", "P_14_2"),
            Vat.R5: ("P_13_3", "P_14_3"),
            Vat.NP_I: ("P_13_8", None),
            Vat.NP_II: ("P_13_9", None),
        }[self]

    def of(self, net: Money) -> Money:
        """VAT on a net sum, rounded half up."""
        return Money(round_div(int(net) * self.percent, 100))
