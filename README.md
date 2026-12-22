# ClaimPack — Evidence Packet & Dispute Auditing Agent

**ClaimPack** is an AI-assisted evidence auditing agent that ingests messy claim folders (receipts, emails, booking confirmations, invoices, PDFs, and receipt photos), runs **deterministic cross-document consistency checks**, redacts sensitive PII on export, and compiles a submission-ready **Evidence Packet** (chronological timeline + indexed checklist + audit findings + draft dispute cover letter).

---

## Why ClaimPack?

Generic chatbots can draft a polite complaint letter, but they don't **audit your actual proof**. Claims and chargebacks get rejected for avoidable paperwork errors:
- Missing required documents (e.g., no carrier delay notice)
- Undated receipts or missing amounts
- Mismatched PNR / booking reference IDs across documents
- Duplicate or out-of-window expense claims

ClaimPack separates **fact extraction** (offline heuristic by default, or optional LLM/Vision adapter) from a **deterministic verification engine**, so every finding is reproducible, testable, and cited.

---

## Architecture

```text
sample_case/ (txt, md, json, csv, eml, pdf, png, jpg)
        │
        ▼
  ingest.py          ──▶ Text + PDF (pypdf) + Image OCR (pytesseract / Vision API)
        │
        ▼
  extract.py         ──▶ Pluggable Extractor (HeuristicExtractor | OpenAICompatibleExtractor)
        │
        ▼
  audit.py           ──▶ Deterministic Rules (Completeness, PNR match, Dates, Duplicates, Totals)
        │
        ▼
  redact.py          ──▶ Optional PII Redaction (cards, phones, emails, SSNs)
        │
        ▼
  packet.py / web.py ──▶ evidence_packet.md + audit_report.json + Drag-and-Drop Web UI
```

---

## Quickstart (Zero Dependencies)

### 1. Run the CLI Demo

```bash
cd claimpack
$env:PYTHONPATH="src"   # On Linux/macOS: export PYTHONPATH=src
python -m claimpack audit sample_case --claim-type airline_delay --claimant "Aarav Sharma" --redact-pii --out out
```

Inspect the generated files:
- `out/evidence_packet.md` — Submission-ready dossier & cover letter
- `out/audit_report.json` — Machine-readable audit findings and extracted facts

### 2. Launch the Drag-and-Drop Web UI

```bash
$env:PYTHONPATH="src"
python -m claimpack web --port 8000
```

Open `http://127.0.0.1:8000` in your browser to drag-and-drop evidence files, toggle PII redaction, inspect audit findings, and download `.md` / `.json` packets.

### Optional: Install Gemini, PDF, OCR & LLM Support

```bash
pip install -e ".[gemini,ocr,dev]"

# Recommended: use Google Gemini (gemini-4-hydrogen) for multimodal structured extraction
$env:GEMINI_API_KEY="AIza..."
python -m claimpack audit sample_case --claim-type airline_delay --use-gemini

# Alternative: use an OpenAI-compatible model for extraction & image transcription
$env:OPENAI_API_KEY="sk-..."
python -m claimpack audit sample_case --claim-type airline_delay --use-llm
```

---

## Supported Claim Types

- `airline_delay` — Airline Delay / Cancellation Reimbursement
- `warranty_claim` — Product Warranty & Repair/Replacement Claim
- `security_deposit` — Rental Security Deposit Dispute
- `chargeback` — Card Chargeback / Merchant Dispute

---

## Running Tests

```bash
$env:PYTHONPATH="src"
python -m unittest discover -s tests -v
```
