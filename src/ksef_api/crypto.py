"""The primitives KSeF needs: RSA-OAEP(SHA-256) with the Ministry's public key, AES-256-CBC with PKCS#7
for the invoice, and base64 SHA-256 hashes."""

from __future__ import annotations

import base64
import binascii
import hashlib
import os

from cryptography import x509
from cryptography.hazmat.primitives import hashes, padding
from cryptography.hazmat.primitives.asymmetric import padding as asym_padding
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def unb64(text: str) -> bytes:
    try:
        return base64.b64decode(text.strip(), validate=True)
    except (binascii.Error, ValueError) as e:
        raise ValueError(f"bad base64: {e}") from None


def sha256_b64(data: bytes) -> str:
    return b64(hashlib.sha256(data).digest())


def public_key_from_certificate(der_b64: str) -> RSAPublicKey:
    """RSA public key out of a base64 DER X.509 certificate (as `/security/public-key-certificates` has it)."""
    der = unb64(der_b64)
    try:
        cert = x509.load_der_x509_certificate(der)
    except ValueError as e:
        raise ValueError(f"bad certificate: {e}") from None
    key = cert.public_key()
    if not isinstance(key, RSAPublicKey):
        raise ValueError("not an RSA key")
    return key


def rsa_encrypt(key: RSAPublicKey, data: bytes) -> bytes:
    oaep = asym_padding.OAEP(
        mgf=asym_padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None
    )
    try:
        return key.encrypt(data, oaep)
    except ValueError as e:
        raise ValueError(f"RSA encryption failed: {e}") from None


def aes_encrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    if len(key) != 32 or len(iv) != 16:
        raise ValueError("AES-256-CBC needs a 32-byte key and a 16-byte IV")
    padder = padding.PKCS7(128).padder()
    padded = padder.update(data) + padder.finalize()
    enc = Cipher(algorithms.AES256(key), modes.CBC(iv)).encryptor()
    return enc.update(padded) + enc.finalize()


def random_bytes(n: int) -> bytes:
    return os.urandom(n)
