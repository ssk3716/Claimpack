"""Unit tests for fact extraction."""

from __future__ import annotations

import unittest

from claimpack.extract import HeuristicExtractor
from claimpack.models import EvidenceDocument


class TestHeuristicExtractor(unittest.TestCase):
    def setUp(self) -> None:
        self.extractor = HeuristicExtractor()

    def test_extracts_booking_confirmation_fields(self) -> None:
        doc = EvidenceDocument(
            doc_id="d1",
            filename="booking_confirmation.txt",
            filepath="/tmp/booking_confirmation.txt",
            extension=".txt",
            raw_text=(
                "Booking Confirmation\n"
                "PNR: AB12CD\n"
                "Flight Number: SL-101\n"
                "Departure: 14 Nov 2026\n"
            ),
            size_bytes=80,
        )
        fact = self.extractor.extract(doc)
        self.assertEqual(fact.doc_category, "booking_confirmation")
        self.assertIn("2026-11-14", fact.dates)
        self.assertIn("AB12CD", fact.reference_ids)

    def test_extracts_receipt_amount_and_currency(self) -> None:
        doc = EvidenceDocument(
            doc_id="d2",
            filename="hotel_receipt.txt",
            filepath="/tmp/hotel_receipt.txt",
            extension=".txt",
            raw_text="Grand Hotel\nReceipt\nDate: 2026-11-14\nTotal Paid: USD 145.50\n",
            size_bytes=60,
        )
        fact = self.extractor.extract(doc)
        self.assertEqual(fact.doc_category, "receipt")
        self.assertEqual(fact.currency, "USD")
        self.assertEqual(fact.amounts, [145.50])
        self.assertEqual(fact.dates, ["2026-11-14"])


if __name__ == "__main__":
    unittest.main()
