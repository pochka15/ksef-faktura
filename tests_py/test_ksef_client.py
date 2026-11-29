import json
from datetime import UTC, datetime

import pytest

from ksef_api import crypto
from ksef_api.client import Client, OutcomeUnknown, Rejected
from ksef_api.env import Env, parse_env
from ksef_api.http import FakeTransport, Response, TransportError
from ksef_fixtures import TEST_CERT_B64, aes_decrypt, rsa_decrypt


def keys(usage: str) -> str:
    return json.dumps(
        [
            {
                "certificate": "MAo=",
                "publicKeyId": "OTHER",
                "usage": ["SomethingElse"],
                "validFrom": "2025-01-01",
            },
            {
                "certificate": TEST_CERT_B64,
                "publicKeyId": "KEY-ID",
                "usage": [usage],
                "validFrom": "2025-09-29T06:03:18+00:00",
                "validTo": "2027-09-29T06:03:18+00:00",
                "certificateId": "c",
            },
        ]
    )


def client(replies: list[tuple[int, str]]) -> tuple[Client, FakeTransport]:
    http = FakeTransport(replies)
    return Client(http, Env("test"), pause=lambda _s: None), http


def authenticated(replies: list[tuple[int, str]]) -> tuple[Client, FakeTransport]:
    c, http = client(replies)
    c.access_token = "ACCESS"
    return c, http


def body(http: FakeTransport, i: int):
    return http.requests[i].json


def test_token_login_encrypts_token_and_timestamp():
    c, http = client(
        [
            (200, keys("KsefTokenEncryption")),
            (200, '{"challenge":"CH","timestampMs":1760000000000,"timestamp":"x","clientIp":"1.1.1.1"}'),
            (202, '{"referenceNumber":"AUTH-REF","authenticationToken":{"token":"AUTH","validUntil":"x"}}'),
            (200, '{"status":{"code":100,"description":"W toku"}}'),
            (200, '{"status":{"code":200,"description":"OK"}}'),
            (
                200,
                '{"accessToken":{"token":"ACCESS","validUntil":"x"},"refreshToken":{"token":"R","validUntil":"x"}}',
            ),
            (204, ""),
        ]
    )
    c.authenticate("5265877635", " the-token ")
    assert http.paths() == [
        "GET /security/public-key-certificates",
        "POST /auth/challenge",
        "POST /auth/ksef-token",
        "GET /auth/AUTH-REF",
        "GET /auth/AUTH-REF",
        "POST /auth/token/redeem",
    ]
    login = body(http, 2)
    assert login["challenge"] == "CH"
    assert login["contextIdentifier"] == {"type": "Nip", "value": "5265877635"}
    assert login["publicKeyId"] == "KEY-ID"
    assert rsa_decrypt(crypto.unb64(login["encryptedToken"])) == b"the-token|1760000000000"
    assert http.requests[3].bearer == "AUTH"
    assert c.access_token == "ACCESS"
    c.logout()
    assert http.paths()[6] == "DELETE /auth/sessions/current"
    assert c.access_token is None


def test_refused_login_explains_why():
    c, _ = client(
        [
            (200, keys("KsefTokenEncryption")),
            (200, '{"challenge":"CH","timestampMs":1}'),
            (202, '{"referenceNumber":"R","authenticationToken":{"token":"A"}}'),
            (200, '{"status":{"code":450,"description":"Błędny token","details":["Token unieważniony"]}}'),
        ]
    )
    with pytest.raises(ValueError, match=r"450 Błędny token \(Token unieważniony\)"):
        c.authenticate("5265877635", "t")


def test_sends_an_encrypted_invoice_and_collects_the_upo():
    c, http = authenticated(
        [
            (200, keys("SymmetricKeyEncryption")),
            (201, '{"referenceNumber":"S1","validUntil":"x"}'),
            (202, '{"referenceNumber":"I1"}'),
            (200, '{"status":{"code":150,"description":"Trwa przetwarzanie"}}'),
            (
                200,
                '{"status":{"code":200,"description":"Sukces"},"ksefNumber":"5265877635-20260930-0102030405A1-B2"}',
            ),
            (204, ""),
            (200, "<UPO/>"),
        ]
    )
    xml = "<Faktura>zażółć</Faktura>".encode()
    sent = c.send_invoice(xml)
    assert sent.ksef_number == "5265877635-20260930-0102030405A1-B2"
    assert (sent.session_reference, sent.invoice_reference) == ("S1", "I1")
    assert sent.upo == "<UPO/>"
    assert http.paths()[5:] == [
        "POST /sessions/online/S1/close",
        "GET /sessions/S1/invoices/ksef/5265877635-20260930-0102030405A1-B2/upo",
    ]
    opened = body(http, 1)
    assert opened["formCode"] == {"systemCode": "FA (3)", "schemaVersion": "1-0E", "value": "FA"}
    key = rsa_decrypt(crypto.unb64(opened["encryption"]["encryptedSymmetricKey"]))
    iv = crypto.unb64(opened["encryption"]["initializationVector"])
    send = body(http, 2)
    encrypted = crypto.unb64(send["encryptedInvoiceContent"])
    assert aes_decrypt(key, iv, encrypted) == xml
    assert send["invoiceHash"] == crypto.sha256_b64(xml)
    assert send["invoiceSize"] == len(xml)
    assert send["encryptedInvoiceHash"] == crypto.sha256_b64(encrypted)
    assert send["encryptedInvoiceSize"] == len(encrypted)


def test_a_rejected_invoice_still_closes_the_session():
    c, http = authenticated(
        [
            (200, keys("SymmetricKeyEncryption")),
            (201, '{"referenceNumber":"S1"}'),
            (202, '{"referenceNumber":"I1"}'),
            (
                200,
                '{"status":{"code":440,"description":"Duplikat faktury","extensions":{"originalKsefNumber":"X"}}}',
            ),
            (204, ""),
        ]
    )
    with pytest.raises(Rejected) as e:
        c.send_invoice(b"<Faktura/>")
    assert "440 Duplikat faktury" in str(e.value)
    assert 'originalKsefNumber="X"' in str(e.value)
    assert http.paths()[-1] == "POST /sessions/online/S1/close"


def test_an_unconfirmed_upload_is_unknown_not_rejected_and_can_be_resumed():
    c, http = authenticated(
        [
            (200, keys("SymmetricKeyEncryption")),
            (201, '{"referenceNumber":"S1"}'),
            (202, '{"referenceNumber":"I1"}'),
            *[(200, '{"status":{"code":150}}')] * 90,
            (204, ""),
        ]
    )
    with pytest.raises(OutcomeUnknown, match="uploaded but KSeF did not confirm it") as e:
        c.send_invoice(b"<Faktura/>")
    assert (e.value.session_reference, e.value.invoice_reference) == ("S1", "I1")
    assert http.paths()[-1] == "POST /sessions/online/S1/close"

    http.replies.extend(
        Response(s, b) for s, b in [(200, '{"status":{"code":200},"ksefNumber":"K"}'), (200, "<UPO/>")]
    )
    http.requests.clear()
    sent = c.resume("S1", "I1")
    assert (sent.ksef_number, sent.upo) == ("K", "<UPO/>")
    assert http.paths() == ["GET /sessions/S1/invoices/I1", "GET /sessions/S1/invoices/ksef/K/upo"]


def test_missing_upo_is_none_after_retries():
    pauses: list[float] = []
    http = FakeTransport(
        [
            (200, keys("SymmetricKeyEncryption")),
            (201, '{"referenceNumber":"S1"}'),
            (202, '{"referenceNumber":"I1"}'),
            (200, '{"status":{"code":200},"ksefNumber":"K"}'),
            (500, "close failed"),
            *[(404, "") for _ in range(5)],
        ]
    )
    c = Client(http, Env("test"), pause=pauses.append)
    c.access_token = "ACCESS"
    sent = c.send_invoice(b"<F/>")
    assert sent.ksef_number == "K"
    assert sent.upo is None
    assert pauses == [2.0] * 4


def test_unauthenticated_and_polling_limits():
    c, _ = client([])
    with pytest.raises(ValueError, match="not authenticated"):
        c.send_invoice(b"x")
    c, http = authenticated([(200, '{"status":{"code":100}}')] * 90)
    with pytest.raises(ValueError, match="still processing after 90 checks"):
        c._poll("/auth/X", None, (100,))
    assert len(http.requests) == 90


def test_lists_issued_invoices_across_pages():
    def page(more: bool, n: str) -> str:
        meta = {
            "ksefNumber": n,
            "invoiceNumber": "1/09/2026",
            "issueDate": "2026-09-30",
            "buyer": {"name": "Klient"},
            "grossAmount": 20664.00,
        }
        return json.dumps({"hasMore": more, "isTruncated": False, "invoices": [meta]})

    c, http = authenticated([(200, page(True, "A")), (200, page(False, "B"))])
    lst = c.issued_invoices(datetime(2026, 7, 1, tzinfo=UTC), datetime(2026, 10, 8, tzinfo=UTC))
    assert [m.ksef_number for m in lst] == ["A", "B"]
    assert lst[0].gross == 20664
    assert (lst[0].buyer, lst[0].invoice_number) == ("Klient", "1/09/2026")
    assert str(lst[0].issue_date) == "2026-09-30"
    assert http.paths()[1].endswith("pageOffset=1")
    assert body(http, 0) == {
        "subjectType": "Subject1",
        "dateRange": {"dateType": "Issue", "from": "2026-07-01T00:00:00Z", "to": "2026-10-08T00:00:00Z"},
    }


def test_http_errors_show_ksef_exception_details():
    c, _ = authenticated(
        [
            (
                400,
                '{"exception":{"exceptionDetailList":[{"exceptionCode":21405,"exceptionDescription":"Błąd walidacji","details":["P_2 empty"]}]}}',
            )
        ]
    )
    with pytest.raises(ValueError) as e:
        c.download("X")
    assert str(e.value) == "download X: HTTP 400 21405 Błąd walidacji P_2 empty"


def test_problem_details_plain_text_and_transport_errors():
    c, _ = authenticated([(401, '{"title":"Unauthorized","detail":"token expired"}'), (502, "x" * 500)])
    with pytest.raises(ValueError, match="HTTP 401 Unauthorized token expired"):
        c.download("X")
    with pytest.raises(ValueError) as e:
        c.download("X")
    assert str(e.value).endswith("x" * 300) and len(str(e.value)) < 340
    c, _ = authenticated([])
    with pytest.raises(TransportError):
        c.download("X")


def test_env_urls_and_parsing():
    assert parse_env(" Production ") == Env("prod")
    assert parse_env("te") == Env("test")
    with pytest.raises(ValueError, match="use test, demo or prod"):
        parse_env("live")
    _, http = authenticated([(200, "<x/>")])
    Client(http, Env("prod")).access_token = "A"
    c = Client(http, Env("demo"))
    c.access_token = "A"
    c.download("K")
    assert http.requests[0].url == "https://api-demo.ksef.mf.gov.pl/v2/invoices/ksef/K"
