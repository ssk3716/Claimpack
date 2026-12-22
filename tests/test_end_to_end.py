"""End-to-end integration test on sample_case."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from claimpack.cli import main


class TestEndToEnd(unittest.TestCase):
    def test_sample_case_cli(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        sample_dir = repo_root / "sample_case"
        with tempfile.TemporaryDirectory() as tmp:
            exit_code = main([
                "audit",
                str(sample_dir),
                "--claim-type",
                "airline_delay",
                "--claimant",
                "Aarav Sharma",
                "--out",
                tmp,
            ])
            self.assertEqual(exit_code, 0)
            md_path = Path(tmp) / "evidence_packet.md"
            json_path = Path(tmp) / "audit_report.json"
            self.assertTrue(md_path.exists())
            self.assertTrue(json_path.exists())

            md_text = md_path.read_text(encoding="utf-8")
            self.assertIn("Evidence Packet: Airline Delay / Cancellation Reimbursement", md_text)
            self.assertIn("UNDATED_EXPENSE", md_text)
            self.assertIn("USD 187.50", md_text)


if __name__ == "__main__":
    unittest.main()
