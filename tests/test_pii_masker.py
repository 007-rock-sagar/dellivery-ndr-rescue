import logging
from app.pii_masker import PiiLogFilter, PiiMasker, decrypt_secret, encrypt_secret


def test_pii_masker_reversible():
    masker = PiiMasker(
        {
            "name": "Kavya Sharma",
            "phone": "9167021521",
            "address": {"line1": "108, Civil Lines", "city": "Mumbai", "pincode": "400013"},
        }
    )
    raw = "Hi Kavya Sharma, call 9167021521 at 108, Civil Lines or mail kavya@example.com"
    masked = masker.mask_text(raw)
    assert "Kavya Sharma" not in masked
    assert "9167021521" not in masked
    assert "108, Civil Lines" not in masked
    assert "kavya@example.com" not in masked
    assert "[NAME_1]" in masked
    assert "[PHONE_1]" in masked
    assert "[ADDR_1]" in masked
    assert "[EMAIL_1]" in masked
    assert masker.unmask_text(masked) == raw


def test_secret_encryption_roundtrip():
    secret = "tms_live_tenant_key_12345"
    enc = encrypt_secret(secret)
    assert enc != secret
    assert decrypt_secret(enc) == secret


def test_pii_log_filter():
    flt = PiiLogFilter()
    rec = logging.LogRecord(
        "test", logging.INFO, "", 0, "Customer 9876543210 email test@acme.in", (), None
    )
    flt.filter(rec)
    assert "9876543210" not in rec.msg
    assert "test@acme.in" not in rec.msg
    assert "[PHONE_REDACTED]" in rec.msg
    assert "[EMAIL_REDACTED]" in rec.msg
