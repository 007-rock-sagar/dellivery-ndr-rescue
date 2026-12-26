import hashlib
import logging
import re
from typing import Any
from cryptography.fernet import Fernet, InvalidToken
from app.config import get_settings


PHONE_RE = re.compile(r"(?<!\d)(?:\+?91[\s\-]?)?[6-9]\d{9}(?!\d)")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PINCODE_IN_TEXT_RE = re.compile(r"(?<!\d)[1-9]\d{5}(?!\d)")


def _fernet() -> Fernet:
    return Fernet(get_settings().fernet_key)


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return ""


def hash_key(value: str) -> str:
    if not value:
        return ""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class PiiMasker:
    """Deterministic, reversible PII masker for names, phones, addresses, and emails."""

    def __init__(self, known_pii: dict[str, Any] | None = None):
        self._forward: dict[str, str] = {}
        self._reverse: dict[str, str] = {}
        self._counters: dict[str, int] = {
            "NAME": 0,
            "PHONE": 0,
            "ADDR": 0,
            "EMAIL": 0,
        }
        if known_pii:
            self.register_known_pii(known_pii)

    def _token(self, kind: str, raw: str) -> str:
        clean = raw.strip()
        if not clean:
            return raw
        if clean in self._forward:
            return self._forward[clean]
        self._counters[kind] += 1
        tok = f"[{kind}_{self._counters[kind]}]"
        self._forward[clean] = tok
        self._reverse[tok] = clean
        return tok

    def register_known_pii(self, pii: dict[str, Any]) -> None:
        if name := pii.get("name"):
            self._token("NAME", str(name))
        if phone := pii.get("phone"):
            self._token("PHONE", str(phone))
        if email := pii.get("email"):
            self._token("EMAIL", str(email))
        addr = pii.get("address")
        if isinstance(addr, dict):
            if line1 := addr.get("line1"):
                self._token("ADDR", str(line1))
        elif isinstance(addr, str) and addr:
            self._token("ADDR", addr)

    def mask_text(self, text: str) -> str:
        if not text:
            return text
        masked = text
        # Replace longest known values first
        for raw, tok in sorted(
            self._forward.items(), key=lambda kv: len(kv[0]), reverse=True
        ):
            if raw and raw in masked:
                masked = masked.replace(raw, tok)

        masked = PHONE_RE.sub(lambda m: self._token("PHONE", m.group(0)), masked)
        masked = EMAIL_RE.sub(lambda m: self._token("EMAIL", m.group(0)), masked)
        return masked

    def unmask_text(self, text: str) -> str:
        if not text:
            return text
        out = text
        for tok, raw in self._reverse.items():
            out = out.replace(tok, raw)
        return out

    def mask_dict(self, data: Any) -> Any:
        if isinstance(data, dict):
            out = {}
            for k, v in data.items():
                lk = k.lower()
                if lk in ("phone", "customer_phone", "mobile", "tms_api_key", "api_key"):
                    out[k] = self._token("PHONE", str(v)) if "phone" in lk or "mobile" in lk else "[REDACTED_KEY]"
                elif lk in ("name", "customer_name"):
                    out[k] = self._token("NAME", str(v)) if v else v
                elif lk in ("line1", "address_line1", "street"):
                    out[k] = self._token("ADDR", str(v)) if v else v
                elif lk in ("email", "customer_email"):
                    out[k] = self._token("EMAIL", str(v)) if v else v
                else:
                    out[k] = self.mask_dict(v)
            return out
        if isinstance(data, list):
            return [self.mask_dict(item) for item in data]
        if isinstance(data, str):
            return self.mask_text(data)
        return data


class PiiLogFilter(logging.Filter):
    """Sanitizes phone numbers and emails from all Python application logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = PHONE_RE.sub("[PHONE_REDACTED]", record.msg)
            record.msg = EMAIL_RE.sub("[EMAIL_REDACTED]", record.msg)
        return True
