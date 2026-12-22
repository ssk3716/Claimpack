"""Evidence packet & dispute cover-letter generator."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from .models import AuditReport, Severity
from .redact import redact_pii
from .templates import get_template


def render_markdown_packet(report: AuditReport, *, redact: bool = False) -> str:
    """Render a submission-ready Markdown dossier from an AuditReport."""
    template = get_template(report.claim_type)
    status_label = "READY FOR SUBMISSION" if report.is_submission_ready else "NEEDS ATTENTION BEFORE SUBMISSION"

    lines: list[str] = [
        f"# Evidence Packet: {template.display_name}",
        "",
        f"- **Claimant:** {report.claimant_name}",
        f"- **Generated:** {date.today().isoformat()}",
        f"- **Readiness Score:** {report.readiness_score}/100 (`{status_label}`)",
        f"- **Total Claimed Expenses:** {report.currency} {report.total_claimed_amount:,.2f}",
        "",
        "---",
        "",
        "## 1. Audit Findings & Action Items",
        "",
    ]

    if not report.findings:
        lines.append("- No issues detected. All required evidence and consistency checks passed.")
    else:
        for f in report.findings:
            icon = {
                Severity.CRITICAL: "[CRITICAL]",
                Severity.WARNING: "[WARNING]",
                Severity.INFO: "[INFO]",
            }[f.severity]
            docs = f" *(Docs: {', '.join(f.affected_docs)})*" if f.affected_docs else ""
            lines.append(f"- **{icon} {f.title}** (`{f.rule_id}`): {f.detail}{docs}")

    lines.extend([
        "",
        "## 2. Indexed Evidence Checklist",
        "",
        "| # | File | Category | Dates | Amount | Reference IDs |",
        "|---|---|---|---|---|---|",
    ])

    for idx, doc in enumerate(report.documents, start=1):
        dates_str = ", ".join(doc.dates) if doc.dates else "—"
        amt_str = f"{doc.currency or report.currency} {doc.amounts[-1]:,.2f}" if doc.amounts else "—"
        refs_str = ", ".join(doc.reference_ids) if doc.reference_ids else "—"
        lines.append(
            f"| {idx} | `{doc.filename}` | `{doc.doc_category}` | {dates_str} | {amt_str} | {refs_str} |"
        )

    lines.extend([
        "",
        "## 3. Chronological Timeline",
        "",
    ])
    if not report.timeline:
        lines.append("- No dated events extracted.")
    else:
        for item in report.timeline:
            lines.append(f"- **{item['date']}** — `{item['filename']}` (`{item['category']}`): {item['summary']}")

    lines.extend([
        "",
        "## 4. Draft Dispute / Claim Cover Letter",
        "",
        f"**Subject:** {template.letter_subject}",
        "",
        "To Whom It May Concern,",
        "",
        template.letter_intro,
        "",
        (
            f"Enclosed are **{len(report.documents)} supporting documents** totaling "
            f"**{report.currency} {report.total_claimed_amount:,.2f}** in documented expenses:"
        ),
        "",
    ])

    for idx, doc in enumerate(report.documents, start=1):
        lines.append(f"{idx}. `{doc.filename}` ({doc.doc_category})")

    lines.extend([
        "",
        "Please review the attached indexed evidence and confirm reimbursement/resolution within 14 business days.",
        "",
        "Sincerely,",
        f"{report.claimant_name}",
        "",
    ])

    output = "\n".join(lines)
    return redact_pii(output) if redact else output


def write_packet_outputs(
    report: AuditReport,
    output_dir: str | Path,
    *,
    redact: bool = False,
) -> tuple[Path, Path]:
    """Write `evidence_packet.md` and `audit_report.json` to output_dir."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    md_path = out / "evidence_packet.md"
    json_path = out / "audit_report.json"

    md_path.write_text(render_markdown_packet(report, redact=redact), encoding="utf-8")
    json_text = json.dumps(report.to_dict(), indent=2)
    if redact:
        json_text = redact_pii(json_text)
    json_path.write_text(json_text, encoding="utf-8")
    return md_path, json_path
