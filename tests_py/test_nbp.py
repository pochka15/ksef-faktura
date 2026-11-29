from datetime import date

import pytest

from ksef_api.http import FakeTransport
from ksef_api.nbp import rate_before


def test_picks_the_last_table_before_the_sale_date():
    http = FakeTransport(
        [
            (
                200,
                """{"table":"A","currency":"euro","code":"EUR","rates":[
                {"no":"146/A/NBP/2026","effectiveDate":"2026-07-30","mid":4.3001},
                {"no":"147/A/NBP/2026","effectiveDate":"2026-07-31","mid":4.3128}]}""",
            )
        ]
    )
    r = rate_before(http, "EUR", date(2026, 8, 1))
    assert (r.rate.xml(), r.table) == ("4.3128", "147/A/NBP/2026")
    assert r.date == date(2026, 7, 31)
    url = http.requests[0].url
    assert url.endswith("/eur/2026-07-18/2026-07-31/?format=json"), url


def test_explains_missing_rates():
    http = FakeTransport([(404, "NotFound - Not Found")])
    with pytest.raises(ValueError, match="no table A rate for XYZ"):
        rate_before(http, "XYZ", date(2026, 8, 1))


def test_other_http_errors_and_empty_answers():
    with pytest.raises(ValueError, match="NBP answered 500: boom"):
        rate_before(FakeTransport([(500, " boom ")]), "EUR", date(2026, 8, 1))
    with pytest.raises(ValueError, match="no rates"):
        rate_before(FakeTransport([(200, '{"rates":[]}')]), "EUR", date(2026, 8, 1))
    with pytest.raises(ValueError, match="no mid rate"):
        rate_before(
            FakeTransport([(200, '{"rates":[{"no":"1","effectiveDate":"2026-07-31","mid":"x"}]}')]),
            "EUR",
            date(2026, 8, 1),
        )
