"""Tests for PII redaction, image/PDF ingestion fallback, and Web UI payload processing."""

from __future__ import annotations

import base64
import tempfile
import unittest
from pathlib import Path

from claimpack.ingest import ingest_directory
from claimpack.redact import redact_pii
from claimpack.web import process_audit_payload


class TestExtras(unittest.TestCase):
    def test_redact_pii_masks_card_phone_email_ssn(self) -> None:
        raw = (
            "Card: 4532 1234 5678 9012\n"
            "Phone: +1 (415) 555-0199\n"
            "Email: aarav.sharma@example.com\n"
            "SSN: 123-45-6789\n"
        )
        cleaned = redact_pii(raw)
        self.assertIn("****-****-****-9012", cleaned)
        self.assertNotIn("4532 1234", cleaned)
        self.assertIn("[REDACTED_PHONE]", cleaned)
        self.assertNotIn("555-0199", cleaned)
        self.assertIn("a***@example.com", cleaned)
        self.assertIn("[REDACTED_ID]", cleaned)
        self.assertNotIn("123-45-6789", cleaned)

    def test_ingest_handles_image_gracefully_without_ocr_deps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            img_path = Path(tmp) / "receipt_photo.png"
            # Minimal 1x1 PNG bytes
            img_path.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
            docs = ingest_directory(tmp)
            self.assertEqual(len(docs), 1)
            self.assertEqual(docs[0].filename, "receipt_photo.png")
            self.assertTrue(len(docs[0].raw_text) > 0)

    def test_web_payload_processing_with_redaction(self) -> None:
        booking = "Booking Confirmation\nPNR: XK942M\nDate: 2026-11-14\nEmail: traveler@example.com\n"
        delay = "Delay Notice\nPNR: XK942M\nDate: 2026-11-14\nFlight delayed.\n"
        hotel = "Hotel Receipt\nDate: 2026-11-14\nTotal Paid: USD 120.00\nCard: 4111 2222 3333 4444\n"

        payload = {
            "claim_type": "airline_delay",
            "claimant_name": "Aarav Sharma",
            "redact_pii": True,
            "files": [
                {"name": "booking.txt", "content_base64": base64.b64encode(booking.encode()).decode()},
                {"name": "delay.txt", "content_base64": base64.b64encode(delay.encode()).decode()},
                {"name": "hotel.txt", "content_base64": base64.b64encode(hotel.encode()).decode()},
            ],
        }
        result = process_audit_payload(payload)
        self.assertTrue(result["report"]["is_submission_ready"])
        self.assertEqual(result["report"]["total_claimed_amount"], 120.0)
        self.assertNotIn("traveler@example.com", result["markdown"])


if __name__ == "__main__":
    unittest.main()
