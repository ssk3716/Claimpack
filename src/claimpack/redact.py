"""Deterministic PII redaction utilities for ClaimPack exports."""

from __future__ import annotations

import re

_CARD_PATTERN = re.compile(r"\b(?:\d[ -]*?){13,19}\b")
_PHONE_PATTERN = re.compile(r"(?<!\w)(?:\+?\d{1,3}[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?)\d{3}[-.\s]?\d{4}(?!\w)")
_EMAIL_PATTERN = re.compile(r"\b([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
_SSN_PATTERN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")


def redact_pii(text: str) -> str:
    """Mask sensitive PII (card numbers, phone numbers, emails, SSNs) in text."""
    if not text:
        return text

    def _mask_card(match: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", match.group(0))
        if 13 <= len(digits) <= 19:
            return f"****-****-****-{digits[-4:]}"
        return match.group(0)

    redacted = _CARD_PATTERN.sub(_mask_card, text)
    redacted = _SSN_PATTERN.sub("[REDACTED_ID]", redacted)
    redacted = _PHONE_PATTERN.sub("[REDACTED_PHONE]", redacted)
    redacted = _EMAIL_PATTERN.sub(r"\1***@\2", redacted)
    return redacted
