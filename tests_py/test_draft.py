from datetime import date

import pytest

from faktura.config import Config
from faktura.draft import Draft, DraftError, Leave, Save, Say
from faktura.model import Line, number_for
from faktura.money import Vat
from samples import EXAMPLE_CONFIG, line


class Fake:
    def next_number(self, issue_date: date) -> str:
        return number_for(1, issue_date)

    def last_lines(self) -> tuple[str, list[Line]] | None:
        return "1/09/2026", [line("Usługi IT", "168", "100", Vat.R23)]


def draft() -> tuple[Draft, Config]:
    config = Config.parse(EXAMPLE_CONFIG.read_text(encoding="utf-8"))[0]
    return Draft(config, date(2026, 10, 8), Fake()), config


def run(d: Draft, config: Config, text: str) -> str:
    step = d.apply(text, config, Fake())
    assert isinstance(step, Say), step
    return step.text


def test_starts_empty_with_defaults_from_config():
    d, _ = draft()
    assert d.invoice.number == "1/10/2026"
    assert d.invoice.due_date == date(2026, 10, 15)
    assert d.invoice.lines == []


def test_add_and_remove_lines():
    d, c = draft()
    out = run(d, c, "add 168 godz. 100,00 23 Usługi IT dla klienta")
    assert "net 16 800,00 + VAT 3 864,00" in out or "net 16 800,00 + VAT 3 864,00" in out, out
    assert d.invoice.lines[0].name == "Usługi IT dla klienta"
    run(d, c, "add 1 szt. 100 8 Licencja")
    run(d, c, "rm 1")
    assert len(d.invoice.lines) == 1
    with pytest.raises(DraftError, match="no line 5"):
        d.apply("rm 5", c, Fake())
    with pytest.raises(DraftError, match="usage"):
        d.apply("add 168 godz.", c, Fake())
    with pytest.raises(ValueError, match="quantity"):
        d.apply("add x godz. 1 23 a", c, Fake())
    run(d, c, "add 156,2 godz 25 np I Web design")
    assert (d.invoice.lines[1].vat, d.invoice.lines[1].name) == (Vat.NP_I, "Web design")


def test_last_copies_the_previous_lines():
    d, c = draft()
    assert "copied from 1/09/2026" in run(d, c, "last")
    assert len(d.invoice.lines) == 1


def test_date_moves_sale_due_and_number_unless_set_by_hand():
    d, c = draft()
    run(d, c, "date 2026-09-30")
    assert d.invoice.number == "1/09/2026"
    assert d.invoice.sale_date == date(2026, 9, 30)
    assert d.invoice.due_date == date(2026, 10, 7)
    run(d, c, "due +14")
    run(d, c, "number FV/7")
    run(d, c, "date 2026-09-29")
    assert d.invoice.number == "FV/7"
    assert d.invoice.due_date == date(2026, 10, 14), "+14 from 09-30 stays"
    run(d, c, "date today")
    assert d.invoice.issue_date == date(2026, 10, 8)
    with pytest.raises(DraftError, match="not a date"):
        d.apply("date 30.09.2026", c, Fake())


def test_buyer_language_save_and_leave():
    d, c = draft()
    with pytest.raises(ValueError, match="no buyer 'nobody'"):
        d.apply("buyer nobody", c, Fake())
    run(d, c, "lang en")
    assert d.invoice.currency == "PLN"
    run(d, c, "currency eur")
    assert d.invoice.currency == "EUR"
    run(d, c, "buyer uk")
    assert d.invoice.currency == "EUR" and d.invoice.buyer.country == "GB"
    with pytest.raises(DraftError):
        d.apply("currency euro", c, Fake())
    with pytest.raises(DraftError, match="use pl or en"):
        d.apply("lang de", c, Fake())
    assert d.preview().startswith("Invoice 1/10/2026 (en)")
    assert d.apply("save", c, Fake()) == Save()
    assert d.apply("back", c, Fake()) == Leave()
    with pytest.raises(DraftError, match="unknown command"):
        d.apply("frobnicate", c, Fake())


def test_buyer_switch_takes_the_buyers_currency_unless_typed():
    d, c = draft()
    run(d, c, "buyer uk")
    assert d.invoice.currency == "EUR"
    run(d, c, "buyer client")
    assert d.invoice.currency == "PLN"


def test_place_and_sold():
    d, c = draft()
    assert run(d, c, "place Kraków") == "place of issue: Kraków"
    assert run(d, c, "place -") == "place of issue: (none)"
    assert d.invoice.place is None
    run(d, c, "sold 2026-10-01")
    run(d, c, "date 2026-10-20")
    assert d.invoice.sale_date == date(2026, 10, 1)
    assert run(d, c, "") == ""
