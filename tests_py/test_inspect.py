from datetime import date

import pytest

from faktura.inspect import XmlError, compare, leaves
from faktura.money import Quantity
from faktura.xml import fa3
from samples import sample


def test_leaves_include_attributes_without_namespaces():
    found = leaves('<a:Faktura xmlns:a="x"><a:K kod="FA (3)">FA</a:K><E/></a:Faktura>')
    assert found == [("Faktura/K@kod", "FA (3)"), ("Faktura/K", "FA"), ("Faktura/E", "")]


def test_malformed_xml_is_an_error():
    with pytest.raises(XmlError, match="XML error"):
        leaves("<a><b></a>")


def test_next_month_is_consistent_with_this_month():
    nxt = sample()
    nxt.number = "1/10/2026"
    nxt.issue_date = date(2026, 10, 31)
    nxt.lines[0].quantity = Quantity.parse("160")
    c = compare(fa3(nxt), fa3(sample()))
    assert c.is_consistent, c.render()
    assert len(c.varying) >= 4, c


def test_reports_structure_and_fixed_value_differences():
    ours = fa3(sample())
    reference = ours.replace("<GV>2</GV>", "<GV>2</GV>\n<NrKlienta>7</NrKlienta>").replace(
        "<P_12>23</P_12>", "<P_12>8</P_12>"
    )
    c = compare(ours, reference)
    assert c.missing == ["Faktura/Podmiot2/NrKlienta"]
    assert c.different[0][0] == "Faktura/Fa/FaWiersz/P_12"
    assert "consider adding" in c.render()
