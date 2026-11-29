"""Checksums for Polish tax ids (NIP) and bank account numbers (NRB / IBAN), plus random test NIPs."""

from collections.abc import Callable

_NIP_WEIGHTS = (6, 5, 7, 2, 3, 4, 5, 6, 7)
_ASCII_DIGITS = "0123456789"


def _is_ascii_alpha(text: str) -> bool:
    return text.isascii() and text.isalpha()


def digits(text: str) -> str:
    """Digits only: `526-587-76-35` and `PL5265877635` both become `5265877635`."""
    return "".join(c for c in text if c in _ASCII_DIGITS)


def _nip_check_digit(first_nine: list[int]) -> int | None:
    total = sum(d * w for d, w in zip(first_nine, _NIP_WEIGHTS, strict=True))
    check = total % 11
    return None if check == 10 else check


def nip_is_valid(nip: str) -> bool:
    d = [int(c) for c in nip if c in _ASCII_DIGITS]
    if len(d) != 10 or len(nip) != 10 or d[0] == 0:
        return False
    return _nip_check_digit(d[:9]) == d[9]


def random_nip(next_int: Callable[[], int]) -> str:
    """A random NIP that passes the checksum, for the shared KSeF test environment (never use a real one
    there). `next_int` supplies the randomness, so the core stays free of it."""
    while True:
        d = [next_int() % 10 for _ in range(9)]
        if d[0] == 0:
            d[0] = 1
        # KSeF also rejects NIPs whose 2nd and 3rd digits are both 0.
        if d[1] == 0 and d[2] == 0:
            continue
        check = _nip_check_digit(d)
        if check is not None:
            return "".join(str(x) for x in [*d, check])


def account_is_valid(account: str) -> bool:
    """Polish account numbers: 26 digits, optionally written with spaces or a `PL` prefix; checked as IBAN."""
    compact = "".join(c for c in account if not c.isspace())
    number = compact.removeprefix("PL")
    if len(number) != 26 or not all(c in _ASCII_DIGITS for c in number):
        return False
    # IBAN mod 97: move "PL" + check digits to the end, letters as numbers (P=25, L=21).
    return int(f"{number[2:]}2521{number[:2]}") % 97 == 1


def compact_account(account: str) -> str:
    """For FA(3) `NrRB`: digits only, or the IBAN without spaces when written with its country prefix
    (`PL61 1090 ...` -> `PL61109010140000071219812874`)."""
    compact = "".join(c for c in account if not c.isspace() and c != "-")
    if _is_ascii_alpha(compact[:2]) and len(compact) > 2:
        return compact.upper()
    return digits(account)


def format_account(account: str) -> str:
    """`61109010140000071219812874` -> `61 1090 1014 0000 0712 1981 2874`; with a prefix, IBAN style
    `PL61 1090 1014 0000 0712 1981 2874`."""
    compact = compact_account(account)
    if len(compact) >= 2 and _is_ascii_alpha(compact[:2]):
        return compact[:2] + format_account(compact[2:])
    d = digits(account)
    if len(d) != 26:
        return account.strip()
    return d[:2] + "".join(f" {d[i : i + 4]}" for i in range(2, 26, 4))
