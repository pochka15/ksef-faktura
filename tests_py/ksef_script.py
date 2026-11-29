"""Canned KSeF answers for the whole login + send + logout flow, in the order the client asks."""

import json

from ksef_fixtures import TEST_CERT_B64

KSEF_NUMBER = "5265877635-20261008-0102030405A1-B2"


def keys(usage: str) -> str:
    return json.dumps(
        [
            {
                "certificate": TEST_CERT_B64,
                "publicKeyId": "KEY-ID",
                "usage": [usage],
                "validFrom": "2025-09-29T06:03:18+00:00",
                "validTo": "2027-09-29T06:03:18+00:00",
                "certificateId": "c",
            }
        ]
    )


def login() -> list[tuple[int, str]]:
    return [
        (200, keys("KsefTokenEncryption")),
        (200, '{"challenge":"CH","timestampMs":1760000000000,"timestamp":"x","clientIp":"1.1.1.1"}'),
        (202, '{"referenceNumber":"AUTH-REF","authenticationToken":{"token":"AUTH","validUntil":"x"}}'),
        (200, '{"status":{"code":200,"description":"OK"}}'),
        (
            200,
            '{"accessToken":{"token":"ACCESS","validUntil":"x"},"refreshToken":{"token":"R","validUntil":"x"}}',
        ),
    ]


def send(upo: str = "<UPO/>") -> list[tuple[int, str]]:
    return [
        *login(),
        (200, keys("SymmetricKeyEncryption")),
        (201, '{"referenceNumber":"S1","validUntil":"x"}'),
        (202, '{"referenceNumber":"I1"}'),
        (200, f'{{"status":{{"code":200,"description":"Sukces"}},"ksefNumber":"{KSEF_NUMBER}"}}'),
        (204, ""),
        (200, upo),
        (204, ""),  # logout
    ]


def fetch(*numbers: str) -> list[tuple[int, str]]:
    metas = [
        {
            "ksefNumber": n,
            "invoiceNumber": "1/09/2026",
            "issueDate": "2026-09-30",
            "buyer": {"name": "Klient"},
            "grossAmount": 20664.0,
        }
        for n in numbers
    ]
    return [*login(), (200, json.dumps({"hasMore": False, "invoices": metas}))]
