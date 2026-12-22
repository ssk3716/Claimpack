"""Unit tests for the deterministic audit engine."""

from __future__ import annotations

import unittest

from claimpack.audit import run_audit
from claimpack.models import ClaimType, ExtractedFact, Severity


class TestAuditEngine(unittest.TestCase):
    def test_flags_missing_required_category_as_critical(self) -> None:
        facts = [
            ExtractedFact(
                doc_id="1",
                filename="booking.txt",
                doc_category="booking_confirmation",
                dates=["2026-11-14"],
                reference_ids=["PNR123"],
            )
        ]
        report = run_audit(facts, ClaimType.AIRLINE_DELAY)
        rule_ids = {f.rule_id for f in report.findings}
        self.assertIn("MISSING_REQUIRED_CATEGORY", rule_ids)
        self.assertFalse(report.is_submission_ready)

    def test_flags_reference_mismatch(self) -> None:
        facts = [
            ExtractedFact(
                doc_id="1",
                filename="booking.txt",
                doc_category="booking_confirmation",
                dates=["2026-11-14"],
                reference_ids=["PNR111"],
            ),
            ExtractedFact(
                doc_id="2",
                filename="delay.txt",
                doc_category="delay_notice",
                dates=["2026-11-14"],
                reference_ids=["PNR999"],
            ),
            ExtractedFact(
                doc_id="3",
                filename="hotel.txt",
                doc_category="receipt",
                dates=["2026-11-14"],
                amounts=[100.0],
                currency="USD",
            ),
        ]
        report = run_audit(facts, ClaimType.AIRLINE_DELAY)
        mismatch = [f for f in report.findings if f.rule_id == "REFERENCE_MISMATCH"]
        self.assertEqual(len(mismatch), 1)
        self.assertEqual(mismatch[0].severity, Severity.CRITICAL)
        self.assertFalse(report.is_submission_ready)

    def test_flags_undated_and_duplicate_expenses(self) -> None:
        facts = [
            ExtractedFact(
                doc_id="1",
                filename="booking.txt",
                doc_category="booking_confirmation",
                dates=["2026-11-14"],
                reference_ids=["XK942M"],
            ),
            ExtractedFact(
                doc_id="2",
                filename="delay.txt",
                doc_category="delay_notice",
                dates=["2026-11-14"],
                reference_ids=["XK942M"],
            ),
            ExtractedFact(
                doc_id="3",
                filename="meal1.txt",
                doc_category="receipt",
                dates=["2026-11-14"],
                amounts=[25.0],
                currency="USD",
            ),
            ExtractedFact(
                doc_id="4",
                filename="meal2.txt",
                doc_category="receipt",
                dates=["2026-11-14"],
                amounts=[25.0],
                currency="USD",
            ),
            ExtractedFact(
                doc_id="5",
                filename="cab.txt",
                doc_category="receipt",
                dates=[],
                amounts=[18.0],
                currency="USD",
            ),
        ]
        report = run_audit(facts, ClaimType.AIRLINE_DELAY)
        rule_ids = {f.rule_id for f in report.findings}
        self.assertIn("POTENTIAL_DUPLICATE", rule_ids)
        self.assertIn("UNDATED_EXPENSE", rule_ids)
        self.assertEqual(report.total_claimed_amount, 68.0)


if __name__ == "__main__":
    unittest.main()
