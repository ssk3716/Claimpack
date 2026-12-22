"""Pluggable fact extraction (offline heuristic + optional LLM adapter)."""

from __future__ import annotations

import base64
import json
import os
import re
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Protocol

from .models import EvidenceDocument, ExtractedFact


class Extractor(Protocol):
    """Interface for extracting structured facts from an EvidenceDocument."""

    def extract(self, doc: EvidenceDocument) -> ExtractedFact: ...


_MONTHS = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

_CATEGORY_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("booking_confirmation", ("booking confirmation", "itinerary", "pnr", "flight number", "departure", "passenger")),
    ("delay_notice", ("delayed", "delay notice", "cancellation notice", "rescheduled", "flight disruption", "apologize for the delay")),
    ("boarding_pass", ("boarding pass", "seat", "gate", "boarding time")),
    ("lease_agreement", ("lease", "tenancy", "landlord", "tenant", "security deposit")),
    ("inspection_report", ("inspection", "move-out", "walkthrough", "condition report")),
    ("invoice", ("invoice", "tax invoice", "bill to", "amount due")),
    ("receipt", ("receipt", "paid", "subtotal", "total", "payment method", "hotel", "meal", "cab", "taxi")),
    ("warranty_card", ("warranty", "serial number", "coverage period")),
    ("correspondence", ("subject:", "from:", "to:", "dear ", "regards,", "ticket #")),
    ("notice", ("notice", "deduction", "statement")),
]


def _extract_dates(text: str) -> list[str]:
    found: list[str] = []

    # ISO YYYY-MM-DD
    for m in re.finditer(r"\b(20\d{2})-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])\b", text):
        found.append(m.group(0))

    # DD/MM/YYYY or DD-MM-YYYY
    for m in re.finditer(r"\b(0?[1-9]|[12]\d|3[01])[/-](0?[1-9]|1[0-2])[/-](20\d{2})\b", text):
        day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            found.append(datetime(year, month, day).strftime("%Y-%m-%d"))
        except ValueError:
            pass

    # DD Mon YYYY (e.g., 14 Nov 2026)
    for m in re.finditer(r"\b(0?[1-9]|[12]\d|3[01])\s+([A-Za-z]{3,9})\s+(20\d{2})\b", text):
        day, mon_str, year = int(m.group(1)), m.group(2).lower(), int(m.group(3))
        if mon_str in _MONTHS:
            try:
                found.append(datetime(year, _MONTHS[mon_str], day).strftime("%Y-%m-%d"))
            except ValueError:
                pass

    # Mon DD, YYYY (e.g., Nov 14, 2026)
    for m in re.finditer(r"\b([A-Za-z]{3,9})\s+(0?[1-9]|[12]\d|3[01]),?\s+(20\d{2})\b", text):
        mon_str, day, year = m.group(1).lower(), int(m.group(2)), int(m.group(3))
        if mon_str in _MONTHS:
            try:
                found.append(datetime(year, _MONTHS[mon_str], day).strftime("%Y-%m-%d"))
            except ValueError:
                pass

    # Deduplicate preserving order
    return list(dict.fromkeys(found))


def _extract_amounts_and_currency(text: str) -> tuple[list[float], str | None]:
    amounts: list[float] = []
    detected_currency: str | None = None

    symbol_map = {"$": "USD", "₹": "INR", "€": "EUR", "£": "GBP"}
    for sym, code in symbol_map.items():
        if sym in text:
            detected_currency = detected_currency or code

    for code in ("USD", "INR", "EUR", "GBP"):
        if re.search(rf"\b{code}\b", text, re.IGNORECASE):
            detected_currency = detected_currency or code

    # Prioritize lines with total/amount/paid/charge
    total_patterns = [
        r"(?:grand\s+total|total\s+paid|total\s+amount|total|amount\s+paid|paid|charge)\s*[:\-]?\s*(?:USD|INR|EUR|GBP|[$₹€£])?\s*([0-9][0-9,]*\.?[0-9]{0,2})",
        r"(?:USD|INR|EUR|GBP|[$₹€£])\s*([0-9][0-9,]*\.[0-9]{2})",
    ]
    for pattern in total_patterns:
        for m in re.finditer(pattern, text, re.IGNORECASE):
            raw_num = m.group(1).replace(",", "")
            try:
                val = float(raw_num)
                if val > 0:
                    amounts.append(val)
            except ValueError:
                continue
        if amounts:
            break

    return list(dict.fromkeys(amounts)), detected_currency


def _extract_reference_ids(text: str) -> list[str]:
    refs: list[str] = []
    patterns = [
        r"\b(?:PNR|Booking\s*(?:Ref|Reference|ID)|Confirmation\s*(?:#|No\.?|Code)|Invoice\s*(?:#|No\.?)|Order\s*(?:#|ID)|Claim\s*(?:#|ID)|Ticket\s*(?:#|ID)|Ref(?:erence)?\s*(?:#|ID|No\.?))\s*[:\-]?\s*([A-Z0-9\-]{4,20})\b",
    ]
    for pat in patterns:
        for m in re.finditer(pat, text, re.IGNORECASE):
            candidate = m.group(1).strip().upper()
            if any(ch.isdigit() for ch in candidate) or len(candidate) >= 5:
                refs.append(candidate)
    return list(dict.fromkeys(refs))


def _classify_category(filename: str, text: str) -> str:
    combined = f"{filename}\n{text}".lower()
    best_cat = "unknown"
    best_hits = 0
    for cat, keywords in _CATEGORY_KEYWORDS:
        hits = sum(1 for kw in keywords if kw in combined)
        if hits > best_hits:
            best_hits = hits
            best_cat = cat
    return best_cat


def _extract_vendor(text: str) -> str | None:
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        m = re.match(r"^(?:Vendor|Merchant|Airline|Hotel|Issuer|From|Company)\s*[:\-]\s*(.+)$", stripped, re.IGNORECASE)
        if m:
            return m.group(1).strip()[:80]
    # Fallback: first non-empty short header line
    for line in text.splitlines():
        stripped = line.strip("#* -")
        if 3 <= len(stripped) <= 60 and ":" not in stripped:
            return stripped
    return None


class HeuristicExtractor:
    """Zero-dependency deterministic fact extractor for offline & test use."""

    def extract(self, doc: EvidenceDocument) -> ExtractedFact:
        text = doc.raw_text
        category = _classify_category(doc.filename, text)
        dates = _extract_dates(text)
        amounts, currency = _extract_amounts_and_currency(text)
        refs = _extract_reference_ids(text)
        vendor = _extract_vendor(text)

        non_empty_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        summary = " ".join(non_empty_lines[:2])[:180]

        signals = sum([
            category != "unknown",
            bool(dates),
            bool(amounts),
            bool(refs),
            bool(vendor),
        ])
        confidence = round(min(1.0, 0.2 + signals * 0.16), 2)

        return ExtractedFact(
            doc_id=doc.doc_id,
            filename=doc.filename,
            doc_category=category,
            dates=dates,
            amounts=amounts,
            currency=currency,
            reference_ids=refs,
            vendor_or_entity=vendor,
            summary=summary,
            confidence=confidence,
        )


class OpenAICompatibleExtractor:
    """Optional LLM-backed extractor using stdlib HTTP with heuristic fallback."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str = "gpt-4o-mini",
        base_url: str = "https://api.openai.com/v1/chat/completions",
    ) -> None:
        self.api_key = api_key or os.getenv("OPENAI_API_KEY", "")
        self.model = model
        self.base_url = base_url
        self._fallback = HeuristicExtractor()

    def extract(self, doc: EvidenceDocument) -> ExtractedFact:
        if not self.api_key:
            return self._fallback.extract(doc)

        prompt = (
            "Extract structured facts from this evidence document as strict JSON with keys: "
            "doc_category (one of: booking_confirmation, delay_notice, boarding_pass, receipt, "
            "invoice, lease_agreement, inspection_report, warranty_card, correspondence, notice, unknown), "
            "dates (list of YYYY-MM-DD), amounts (list of floats), currency (3-letter code or null), "
            "reference_ids (list of strings), vendor_or_entity (string or null), summary (short string).\n\n"
            f"Filename: {doc.filename}\nContent:\n{doc.raw_text[:4000]}"
        )
        payload = json.dumps({
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": prompt}],
        }).encode("utf-8")

        req = urllib.request.Request(
            self.base_url,
            data=payload,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            parsed = json.loads(body["choices"][0]["message"]["content"])
            return ExtractedFact(
                doc_id=doc.doc_id,
                filename=doc.filename,
                doc_category=str(parsed.get("doc_category", "unknown")),
                dates=list(parsed.get("dates") or []),
                amounts=[float(x) for x in (parsed.get("amounts") or [])],
                currency=parsed.get("currency"),
                reference_ids=list(parsed.get("reference_ids") or []),
                vendor_or_entity=parsed.get("vendor_or_entity"),
                summary=str(parsed.get("summary", ""))[:180],
                confidence=0.92,
            )
        except Exception:
            return self._fallback.extract(doc)


_GEMINI_EXTRACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "doc_category": {
            "type": "string",
            "enum": [
                "booking_confirmation",
                "delay_notice",
                "boarding_pass",
                "receipt",
                "invoice",
                "lease_agreement",
                "inspection_report",
                "warranty_card",
                "correspondence",
                "notice",
                "unknown",
            ],
        },
        "dates": {"type": "array", "items": {"type": "string"}},
        "amounts": {"type": "array", "items": {"type": "number"}},
        "currency": {"type": ["string", "null"]},
        "reference_ids": {"type": "array", "items": {"type": "string"}},
        "vendor_or_entity": {"type": ["string", "null"]},
        "summary": {"type": "string"},
    },
    "required": [
        "doc_category",
        "dates",
        "amounts",
        "currency",
        "reference_ids",
        "vendor_or_entity",
        "summary",
    ],
}

_IMAGE_MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


class GeminiExtractor:
    """Multimodal structured fact extractor powered by the Google Gemini API (google-genai)."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "")
        self.model = model or os.getenv("GEMINI_MODEL", "gemini-4-hydrogen")
        self._fallback = HeuristicExtractor()

    def _build_client(self):
        from google import genai  # type: ignore[import-not-found]

        return genai.Client(api_key=self.api_key)

    def extract(self, doc: EvidenceDocument) -> ExtractedFact:
        if not self.api_key:
            return self._fallback.extract(doc)

        prompt = (
            "Extract structured dispute-evidence facts from this document. "
            "Normalize all dates to YYYY-MM-DD, extract all monetary amounts as numbers, "
            "detect the 3-letter ISO currency code (or null), extract booking/PNR/invoice/ticket "
            "reference IDs, identify the vendor/airline/entity, and write a concise 1-sentence summary.\n\n"
            f"Filename: {doc.filename}\n"
        )
        if doc.raw_text:
            prompt += f"Extracted Text:\n{doc.raw_text[:8000]}"

        inputs: list[dict[str, str]] = [{"type": "text", "text": prompt}]
        ext = doc.extension.lower()
        if ext in _IMAGE_MIME_TYPES and doc.filepath:
            path = Path(doc.filepath)
            if path.is_file():
                b64 = base64.b64encode(path.read_bytes()).decode("ascii")
                inputs.append(
                    {
                        "type": "image",
                        "data": b64,
                        "mime_type": _IMAGE_MIME_TYPES[ext],
                    }
                )

        try:
            client = self._build_client()
            interaction = client.interactions.create(
                model=self.model,
                input=inputs,
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": _GEMINI_EXTRACTION_SCHEMA,
                },
            )
            parsed = json.loads(interaction.output_text or "{}")
            return ExtractedFact(
                doc_id=doc.doc_id,
                filename=doc.filename,
                doc_category=str(parsed.get("doc_category", "unknown")),
                dates=[str(d) for d in (parsed.get("dates") or [])],
                amounts=[float(x) for x in (parsed.get("amounts") or [])],
                currency=parsed.get("currency"),
                reference_ids=[str(r) for r in (parsed.get("reference_ids") or [])],
                vendor_or_entity=parsed.get("vendor_or_entity"),
                summary=str(parsed.get("summary", ""))[:180],
                confidence=0.95,
            )
        except Exception:
            return self._fallback.extract(doc)
