from faktura.ids import (
    account_is_valid,
    compact_account,
    digits,
    format_account,
    nip_is_valid,
    random_nip,
)

ACCOUNT = "61 1090 1014 0000 0712 1981 2874"


def test_nip_checksum():
    assert nip_is_valid("5265877635")
    assert nip_is_valid("1111111111")
    assert not nip_is_valid("5265877636")
    assert not nip_is_valid("526587763")
    assert not nip_is_valid("526-587-76-35"), "only bare digits go into the XML"
    assert not nip_is_valid("0265877635")


def test_random_nips_are_valid():
    seed = 7

    def next_int() -> int:
        nonlocal seed
        seed = (seed * 1_103_515_245 + 12345) & 0xFFFFFFFF
        return seed >> 16

    for _ in range(50):
        nip = random_nip(next_int)
        assert nip_is_valid(nip), nip
        assert nip[1:3] != "00"


def test_account_checksum_and_format():
    assert account_is_valid(ACCOUNT)
    assert account_is_valid("PL61109010140000071219812874")
    assert not account_is_valid("61 1090 1014 0000 0712 1981 2875")
    assert not account_is_valid("61 1090")
    assert format_account("61109010140000071219812874") == ACCOUNT
    assert format_account("PL61109010140000071219812874") == "PL" + ACCOUNT
    assert format_account("  12 34 ") == "12 34"


def test_digits_and_compact_account():
    assert digits("PL526-587-76-35") == "5265877635"
    assert compact_account(ACCOUNT) == "61109010140000071219812874"
    assert compact_account("pl61 1090 1014 0000 0712 1981 2874") == "PL61109010140000071219812874"
