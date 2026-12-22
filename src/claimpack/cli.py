"""Command-line interface for ClaimPack."""

from __future__ import annotations

import argparse
import sys

from .audit import run_audit
from .extract import Extractor, GeminiExtractor, HeuristicExtractor, OpenAICompatibleExtractor
from .ingest import ingest_directory
from .models import ClaimType
from .packet import write_packet_outputs
from .web import serve_web_ui


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="claimpack",
        description="Evidence Packet & Dispute Auditing Agent",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    audit_cmd = subparsers.add_parser("audit", help="Audit an evidence folder and build a claim packet")
    audit_cmd.add_argument("input_dir", help="Directory containing receipts, emails, PDFs, and notices")
    audit_cmd.add_argument(
        "--claim-type",
        required=True,
        choices=[c.value for c in ClaimType],
        help="Type of claim or dispute",
    )
    audit_cmd.add_argument("--claimant", default="Claimant", help="Claimant full name for the cover letter")
    audit_cmd.add_argument("--out", default="out", help="Output directory for evidence_packet.md and audit_report.json")
    audit_cmd.add_argument(
        "--use-llm",
        action="store_true",
        help="Use OpenAI-compatible extractor/vision when OPENAI_API_KEY is set (falls back to heuristic)",
    )
    audit_cmd.add_argument(
        "--use-gemini",
        action="store_true",
        help="Use Google Gemini (gemini-4-hydrogen) multimodal structured extraction when GEMINI_API_KEY is set",
    )
    audit_cmd.add_argument(
        "--redact-pii",
        action="store_true",
        help="Mask sensitive PII (card numbers, phone numbers, emails, IDs) in exported files",
    )

    web_cmd = subparsers.add_parser("web", help="Launch the local drag-and-drop Web UI")
    web_cmd.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    web_cmd.add_argument("--port", type=int, default=8000, help="Port number (default: 8000)")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "audit":
        docs = ingest_directory(args.input_dir, use_vision=args.use_llm)
        if args.use_gemini:
            extractor: Extractor = GeminiExtractor()
        elif args.use_llm:
            extractor = OpenAICompatibleExtractor()
        else:
            extractor = HeuristicExtractor()
        facts = [extractor.extract(doc) for doc in docs]
        report = run_audit(facts, ClaimType(args.claim_type), claimant_name=args.claimant)
        md_path, json_path = write_packet_outputs(report, args.out, redact=args.redact_pii)

        status = "READY" if report.is_submission_ready else "NEEDS ATTENTION"
        print(f"[ClaimPack] {status} | Score: {report.readiness_score}/100 | Docs: {len(facts)}")
        print(f"[ClaimPack] Total Claimed: {report.currency} {report.total_claimed_amount:,.2f}")
        print(f"[ClaimPack] Findings: {len(report.findings)}")
        for f in report.findings:
            print(f"  - [{f.severity.value}] {f.title} ({f.rule_id})")
        print(f"[ClaimPack] Packet written to: {md_path}")
        print(f"[ClaimPack] Audit JSON written to: {json_path}")
        return 0

    if args.command == "web":
        serve_web_ui(host=args.host, port=args.port)
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
