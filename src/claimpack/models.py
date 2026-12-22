"""Core domain models for ClaimPack."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class ClaimType(str, Enum):
    AIRLINE_DELAY = "airline_delay"
    WARRANTY_CLAIM = "warranty_claim"
    SECURITY_DEPOSIT = "security_deposit"
    CHARGEBACK = "chargeback"


class Severity(str, Enum):
    CRITICAL = "CRITICAL"
    WARNING = "WARNING"
    INFO = "INFO"


@dataclass
class EvidenceDocument:
    """Raw ingested document with source metadata."""

    doc_id: str
    filename: str
    filepath: str
    extension: str
    raw_text: str
    size_bytes: int


@dataclass
class ExtractedFact:
    """Structured facts extracted from a single EvidenceDocument."""

    doc_id: str
    filename: str
    doc_category: str  # e.g., booking_confirmation, delay_notice, receipt, invoice, notice, correspondence, unknown
    dates: list[str] = field(default_factory=list)  # ISO YYYY-MM-DD
    amounts: list[float] = field(default_factory=list)
    currency: str | None = None
    reference_ids: list[str] = field(default_factory=list)
    vendor_or_entity: str | None = None
    summary: str = ""
    confidence: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AuditFinding:
    """A deterministic finding produced by the audit engine."""

    rule_id: str
    severity: Severity
    title: str
    detail: str
    affected_docs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["severity"] = self.severity.value
        return data


@dataclass
class AuditReport:
    """Full audit result across all ingested documents."""

    claim_type: ClaimType
    claimant_name: str
    readiness_score: int  # 0-100
    is_submission_ready: bool
    total_claimed_amount: float
    currency: str
    documents: list[ExtractedFact]
    findings: list[AuditFinding]
    missing_categories: list[str]
    timeline: list[dict[str, str]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "claim_type": self.claim_type.value,
            "claimant_name": self.claimant_name,
            "readiness_score": self.readiness_score,
            "is_submission_ready": self.is_submission_ready,
            "total_claimed_amount": round(self.total_claimed_amount, 2),
            "currency": self.currency,
            "missing_categories": self.missing_categories,
            "documents": [d.to_dict() for d in self.documents],
            "findings": [f.to_dict() for f in self.findings],
            "timeline": self.timeline,
        }
