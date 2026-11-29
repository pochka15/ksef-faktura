import pytest
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey

from ksef_api import crypto
from ksef_fixtures import TEST_CERT_B64, aes_decrypt, rsa_decrypt


def test_rsa_round_trip_through_the_certificate():
    key = crypto.public_key_from_certificate(TEST_CERT_B64)
    assert isinstance(key, RSAPublicKey)
    secret = b"token|1760000000000"
    encrypted = crypto.rsa_encrypt(key, secret)
    assert len(encrypted) == key.key_size // 8
    assert rsa_decrypt(encrypted) == secret
    assert crypto.rsa_encrypt(key, secret) != encrypted, "OAEP is randomised"


def test_aes_round_trip_with_padding():
    key, iv = crypto.random_bytes(32), crypto.random_bytes(16)
    encrypted = crypto.aes_encrypt(key, iv, b"<Faktura/>")
    assert len(encrypted) == 16, "padded to one block"
    assert aes_decrypt(key, iv, encrypted) == b"<Faktura/>"
    assert len(crypto.aes_encrypt(key, iv, b"x" * 16)) == 32, "a full block gets a whole padding block"


def test_aes_known_vector():
    # NIST SP 800-38A F.2.5 CBC-AES256 block 1 (PKCS#7 adds a second block, which we ignore)
    key = bytes.fromhex("603deb1015ca71be2b73aef0857d77811f352c073b6108d72d9810a30914dff4")
    iv = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
    plain = bytes.fromhex("6bc1bee22e409f96e93d7e117393172a")
    assert crypto.aes_encrypt(key, iv, plain)[:16].hex() == "f58c4c04d6e5f1ba779eabfb5f7bfbd6"


def test_hashes_are_base64_sha256():
    assert crypto.sha256_b64(b"abc") == "ungWv48Bz+pBQUDeXa4iI7ADYaOWF3qctBD/YfIAFa0="


def test_bad_inputs_are_value_errors():
    with pytest.raises(ValueError, match="bad base64"):
        crypto.unb64("***")
    with pytest.raises(ValueError, match="bad certificate"):
        crypto.public_key_from_certificate("MAo=")
    with pytest.raises(ValueError):
        crypto.aes_encrypt(b"short", b"x" * 16, b"")
