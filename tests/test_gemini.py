import base64
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from claimpack.extract import GeminiExtractor
from claimpack.models import EvidenceDocument
from claimpack.web import process_audit_payload


class TestGeminiExtractor(unittest.TestCase):
    def test_falls_back_to_heuristic_without_api_key(self) -> None:
        doc = EvidenceDocument(
            doc_id="d1",
            filename="hotel_receipt.txt",
            filepath="/tmp/hotel_receipt.txt",
            extension=".txt",
            raw_text="Hotel Receipt\nDate: 2026-11-14\nTotal: USD 120.00\nPNR: AB1234",
            size_bytes=64,
        )
        with patch.dict("os.environ", {}, clear=True):
            extractor = GeminiExtractor(api_key="")
            fact = extractor.extract(doc)

        self.assertEqual(fact.doc_category, "receipt")
        self.assertEqual(fact.dates, ["2026-11-14"])
        self.assertEqual(fact.amounts, [120.0])
        self.assertEqual(fact.currency, "USD")

    def test_extracts_structured_json_and_image_via_interactions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            img_path = Path(tmp) / "receipt.png"
            img_bytes = b"\x89PNG\r\n\x1a\nfake-png-bytes"
            img_path.write_bytes(img_bytes)

            doc = EvidenceDocument(
                doc_id="img1",
                filename="receipt.png",
                filepath=str(img_path),
                extension=".png",
                raw_text="",
                size_bytes=len(img_bytes),
            )

            mock_client = MagicMock()
            mock_client.interactions.create.return_value = SimpleNamespace(
                output_text=json.dumps({
                    "doc_category": "receipt",
                    "dates": ["2026-12-01"],
                    "amounts": [45.5],
                    "currency": "USD",
                    "reference_ids": ["XYZ999"],
                    "vendor_or_entity": "Airport Express Cab",
                    "summary": "Cab receipt from airport to hotel.",
                })
            )

            extractor = GeminiExtractor(api_key="test-key", model="gemini-4-hydrogen")
            with patch.object(extractor, "_build_client", return_value=mock_client):
                fact = extractor.extract(doc)

            self.assertEqual(fact.doc_category, "receipt")
            self.assertEqual(fact.dates, ["2026-12-01"])
            self.assertEqual(fact.amounts, [45.5])
            self.assertEqual(fact.currency, "USD")
            self.assertEqual(fact.reference_ids, ["XYZ999"])
            self.assertEqual(fact.vendor_or_entity, "Airport Express Cab")
            self.assertEqual(fact.confidence, 0.95)

            call_kwargs = mock_client.interactions.create.call_args.kwargs
            self.assertEqual(call_kwargs["model"], "gemini-4-hydrogen")
            self.assertEqual(call_kwargs["response_format"]["mime_type"], "application/json")
            self.assertEqual(len(call_kwargs["input"]), 2)
            self.assertEqual(call_kwargs["input"][1]["type"], "image")
            self.assertEqual(call_kwargs["input"][1]["mime_type"], "image/png")
            self.assertEqual(
                call_kwargs["input"][1]["data"],
                base64.b64encode(img_bytes).decode("ascii"),
            )

    def test_web_payload_supports_use_gemini_fallback(self) -> None:
        raw = base64.b64encode(b"Booking Confirmation\nPNR: ZX9876\nDate: 2026-12-02").decode("ascii")
        with patch.dict("os.environ", {}, clear=True):
            result = process_audit_payload({
                "claim_type": "airline_delay",
                "claimant_name": "Test User",
                "use_gemini": True,
                "files": [{"name": "booking.txt", "content_base64": raw}],
            })
        self.assertIn("report", result)
        self.assertIn("readiness_score", result["report"])
        self.assertIn("booking.txt", result["markdown"])


if __name__ == "__main__":
    unittest.main()
