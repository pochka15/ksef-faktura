"""Shared helpers for the ksef_api tests: the throwaway Ministry key pair from tests/fixtures."""

from __future__ import annotations

from pathlib import Path

from cryptography.hazmat.primitives import hashes, padding, serialization
from cryptography.hazmat.primitives.asymmetric import padding as asym
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
TEST_CERT_B64 = (FIXTURES / "test-cert.der.b64").read_text().strip()
_KEY = serialization.load_pem_private_key((FIXTURES / "test-key.pem").read_bytes(), password=None)


def rsa_decrypt(data: bytes) -> bytes:
    return _KEY.decrypt(  # type: ignore[union-attr]
        data, asym.OAEP(mgf=asym.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None)
    )


def aes_decrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    dec = Cipher(algorithms.AES256(key), modes.CBC(iv)).decryptor()
    unpadder = padding.PKCS7(128).unpadder()
    return unpadder.update(dec.update(data) + dec.finalize()) + unpadder.finalize()
