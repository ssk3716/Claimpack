"""Deterministic cross-document audit engine for ClaimPack."""

from __future__ import annotations

from collections import defaultdict

from .models import AuditFinding, AuditReport, ClaimType, ExtractedFact, Severity
from .templates import get_template

_EXPENSE_CATEGORIES = {"receipt", "invoice"}


def _primary_amount(fact: ExtractedFact) -> float:
    return fact.amounts[-1] if fact.amounts else 0.0


def run_audit(
    facts: list[ExtractedFact],
    claim_type: ClaimType,
    claimant_name: str = "Claimant",
) -> AuditReport:
    """Run deterministic completeness, consistency, and timeline checks."""
    template = get_template(claim_type)
    findings: list[AuditFinding] = []

    if not facts:
        findings.append(
            AuditFinding(
                rule_id="NO_DOCUMENTS",
                severity=Severity.CRITICAL,
                title="No supported documents found",
                detail="The input directory contained no readable evidence files.",
            )
        )
        return AuditReport(
            claim_type=claim_type,
            claimant_name=claimant_name,
            readiness_score=0,
            is_submission_ready=False,
            total_claimed_amount=0.0,
            currency="USD",
            documents=[],
            findings=findings,
            missing_categories=list(template.required_categories),
            timeline=[],
        )

    present_categories = {f.doc_category for f in facts}
    missing_required = [c for c in template.required_categories if c not in present_categories]
    for cat in missing_required:
        findings.append(
            AuditFinding(
                rule_id="MISSING_REQUIRED_CATEGORY",
                severity=Severity.CRITICAL,
                title=f"Missing required evidence: {cat}",
                detail=f"Claim type '{claim_type.value}' requires at least one '{cat}' document.",
            )
        )

    for cat in template.recommended_categories:
        if cat not in present_categories:
            findings.append(
                AuditFinding(
                    rule_id="MISSING_RECOMMENDED_CATEGORY",
                    severity=Severity.INFO,
                    title=f"Recommended document absent: {cat}",
                    detail=f"Adding a '{cat}' document strengthens your {template.display_name} packet.",
                )
            )

    # Expense-level checks
    expense_docs = [f for f in facts if f.doc_category in _EXPENSE_CATEGORIES]
    currencies_seen: set[str] = set()
    total_claimed = 0.0
    seen_expense_keys: dict[tuple[str, float], list[str]] = defaultdict(list)

    for doc in expense_docs:
        if not doc.dates:
            findings.append(
                AuditFinding(
                    rule_id="UNDATED_EXPENSE",
                    severity=Severity.WARNING,
                    title=f"Undated expense document: {doc.filename}",
                    detail="No date was detected. Reviewers frequently reject undated receipts.",
                    affected_docs=[doc.filename],
                )
            )
        if not doc.amounts:
            findings.append(
                AuditFinding(
                    rule_id="MISSING_AMOUNT",
                    severity=Severity.WARNING,
                    title=f"No monetary amount detected: {doc.filename}",
                    detail="Could not extract a total amount from this expense document.",
                    affected_docs=[doc.filename],
                )
            )
        else:
            amt = _primary_amount(doc)
            total_claimed += amt
            if doc.dates:
                seen_expense_keys[(doc.dates[0], amt)].append(doc.filename)

        if doc.currency:
            currencies_seen.add(doc.currency)

    if len(currencies_seen) > 1:
        findings.append(
            AuditFinding(
                rule_id="MIXED_CURRENCIES",
                severity=Severity.WARNING,
                title="Multiple currencies detected across expenses",
                detail=f"Found currencies: {', '.join(sorted(currencies_seen))}. Include conversion notes in your claim.",
                affected_docs=[d.filename for d in expense_docs if d.currency],
            )
        )

    for (dt, amt), filenames in seen_expense_keys.items():
        if len(filenames) > 1:
            findings.append(
                AuditFinding(
                    rule_id="POTENTIAL_DUPLICATE",
                    severity=Severity.WARNING,
                    title=f"Potential duplicate expense ({dt}, {amt:.2f})",
                    detail="Multiple expense documents share the exact same date and amount.",
                    affected_docs=filenames,
                )
            )

    # Reference ID consistency across non-receipt anchor documents
    if template.require_reference_match:
        anchor_docs = [f for f in facts if f.doc_category not in _EXPENSE_CATEGORIES and f.doc_category != "unknown"]
        anchors_with_refs = [f for f in anchor_docs if f.reference_ids]
        anchors_without_refs = [f for f in anchor_docs if not f.reference_ids]

        for doc in anchors_without_refs:
            findings.append(
                AuditFinding(
                    rule_id="MISSING_REFERENCE_ID",
                    severity=Severity.WARNING,
                    title=f"Missing booking/claim reference ID: {doc.filename}",
                    detail=f"Core document '{doc.doc_category}' has no detectable reference/PNR/order ID.",
                    affected_docs=[doc.filename],
                )
            )

        if len(anchors_with_refs) >= 2:
            ref_sets = [set(d.reference_ids) for d in anchors_with_refs]
            common_refs = set.intersection(*ref_sets)
            if not common_refs:
                findings.append(
                    AuditFinding(
                        rule_id="REFERENCE_MISMATCH",
                        severity=Severity.CRITICAL,
                        title="Reference ID mismatch across core documents",
                        detail="Core documents do not share a common booking/order reference ID.",
                        affected_docs=[d.filename for d in anchors_with_refs],
                    )
                )

    # Chronological timeline & pre-incident expense check
    timeline: list[dict[str, str]] = []
    for doc in facts:
        for dt in doc.dates:
            timeline.append({
                "date": dt,
                "filename": doc.filename,
                "category": doc.doc_category,
                "summary": doc.summary,
            })
    timeline.sort(key=lambda item: (item["date"], item["filename"]))

    anchor_dates = [
        dt
        for f in facts
        if f.doc_category not in _EXPENSE_CATEGORIES
        for dt in f.dates
    ]
    if anchor_dates:
        earliest_anchor = min(anchor_dates)
        for doc in expense_docs:
            if doc.dates and min(doc.dates) < earliest_anchor:
                findings.append(
                    AuditFinding(
                        rule_id="EXPENSE_BEFORE_INCIDENT",
                        severity=Severity.WARNING,
                        title=f"Expense predates primary record: {doc.filename}",
                        detail=f"Expense date {min(doc.dates)} is earlier than earliest core document date {earliest_anchor}.",
                        affected_docs=[doc.filename],
                    )
                )

    # Score calculation
    penalty = 0
    critical_count = 0
    for f in findings:
        if f.severity == Severity.CRITICAL:
            penalty += 25
            critical_count += 1
        elif f.severity == Severity.WARNING:
            penalty += 10
        else:
            penalty += 2

    score = max(0, min(100, 100 - penalty))
    is_ready = critical_count == 0 and score >= 70
    primary_currency = sorted(currencies_seen)[0] if currencies_seen else "USD"

    return AuditReport(
        claim_type=claim_type,
        claimant_name=claimant_name,
        readiness_score=score,
        is_submission_ready=is_ready,
        total_claimed_amount=round(total_claimed, 2),
        currency=primary_currency,
        documents=facts,
        findings=findings,
        missing_categories=missing_required,
        timeline=timeline,
    )
