"""Package 1.11: the TOTP code generator against RFC 6238 Appendix B (SHA-1 seed)."""

import base64

from app.core import totp

# RFC 6238 Appendix B: seed "12345678901234567890", 8 digits, SHA-1.
SEED = base64.b32encode(b"12345678901234567890").decode().rstrip("=")
VECTORS = [
    (59, "94287082"),
    (1111111109, "07081804"),
    (1111111111, "14050471"),
    (1234567890, "89005924"),
    (2000000000, "69279037"),
    (20000000000, "65353130"),
]


def test_rfc_6238_vectors():
    key = totp._key(SEED)
    for when, expected in VECTORS:
        assert totp.hotp(key, when // 30, digits=8) == expected


def test_verify_accepts_drift_and_refuses_replay():
    secret = totp.new_secret()
    now = 1_700_000_000.0
    step = totp.current_step(now)
    code = totp.hotp(totp._key(secret), step)
    assert totp.verify(secret, code, last_step=None, now=now) == step
    assert totp.verify(secret, code, last_step=None, now=now + 30) == step  # one step late
    assert totp.verify(secret, code, last_step=None, now=now + 90) is None  # too late
    assert totp.verify(secret, code, last_step=step, now=now) is None  # replay
    assert totp.verify(secret, "12345", last_step=None, now=now) is None
    assert totp.verify(secret, "abcdef", last_step=None, now=now) is None


def test_secrets_codes_and_uri():
    secret = totp.new_secret()
    assert len(secret) == 32 and secret == secret.upper()
    codes = totp.new_recovery_codes()
    assert len(set(codes)) == 10 and all(len(c) == 9 and c[4] == "-" for c in codes)
    uri = totp.provisioning_uri(secret, "asha@acme.in")
    assert (
        uri.startswith("otpauth://totp/EMS%20Pro%3Aasha%40acme.in?secret=") and "period=30" in uri
    )
