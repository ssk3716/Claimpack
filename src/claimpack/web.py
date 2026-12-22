"""Zero-dependency Web UI server for ClaimPack."""

from __future__ import annotations

import base64
import json
import tempfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .audit import run_audit
from .extract import Extractor, GeminiExtractor, HeuristicExtractor
from .ingest import ingest_directory
from .models import ClaimType
from .packet import render_markdown_packet
from .redact import redact_pii

_HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>ClaimPack — Evidence Packet &amp; Dispute Auditor</title>
  <style>
    :root {
      --bg: #0f172a; --card: #1e293b; --border: #334155;
      --text: #f8fafc; --muted: #94a3b8; --accent: #38bdf8;
      --ok: #22c55e; --warn: #f59e0b; --crit: #ef4444;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0; font-family: system-ui, -apple-system, sans-serif;
      background: var(--bg); color: var(--text); line-height: 1.5;
    }
    .wrap { max-width: 980px; margin: 0 auto; padding: 32px 20px; }
    h1 { margin: 0 0 6px; font-size: 1.75rem; }
    .sub { color: var(--muted); margin-bottom: 24px; }
    .card {
      background: var(--card); border: 1px solid var(--border);
      border-radius: 12px; padding: 20px; margin-bottom: 20px;
    }
    .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
    label { display: block; font-size: 0.85rem; color: var(--muted); margin-bottom: 6px; }
    input[type="text"], select {
      width: 100%; padding: 10px 12px; border-radius: 8px;
      border: 1px solid var(--border); background: #0f172a; color: var(--text);
    }
    .dropzone {
      border: 2px dashed var(--border); border-radius: 10px;
      padding: 28px; text-align: center; cursor: pointer; margin-top: 14px;
      transition: border-color 0.2s;
    }
    .dropzone.drag { border-color: var(--accent); background: rgba(56,189,248,0.08); }
    .row { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: 14px; flex-wrap: wrap; }
    button {
      background: var(--accent); color: #0f172a; font-weight: 600;
      border: 0; padding: 10px 18px; border-radius: 8px; cursor: pointer;
    }
    button.secondary { background: transparent; color: var(--text); border: 1px solid var(--border); }
    button:disabled { opacity: 0.5; cursor: not-allowed; }
    .badge {
      display: inline-block; padding: 2px 8px; border-radius: 999px;
      font-size: 0.75rem; font-weight: 700;
    }
    .CRITICAL { background: rgba(239,68,68,0.2); color: #fca5a5; }
    .WARNING { background: rgba(245,158,11,0.2); color: #fcd34d; }
    .INFO { background: rgba(56,189,248,0.2); color: #7dd3fc; }
    .READY { background: rgba(34,197,94,0.2); color: #86efac; }
    pre {
      background: #0f172a; border: 1px solid var(--border); border-radius: 8px;
      padding: 16px; overflow-x: auto; white-space: pre-wrap; font-size: 0.85rem;
    }
    .hidden { display: none; }
    @media (max-width: 680px) { .grid { grid-template-columns: 1fr; } }
  </style>
</head>
<body>
  <div class="wrap">
    <h1>ClaimPack</h1>
    <div class="sub">Upload messy receipts, emails, and notices to audit completeness and generate a submission-ready evidence packet.</div>

    <div class="card">
      <div class="grid">
        <div>
          <label for="claimType">Claim Type</label>
          <select id="claimType">
            <option value="airline_delay">Airline Delay / Cancellation</option>
            <option value="warranty_claim">Product Warranty Claim</option>
            <option value="security_deposit">Rental Security Deposit Dispute</option>
            <option value="chargeback">Card Chargeback / Merchant Dispute</option>
          </select>
        </div>
        <div>
          <label for="claimant">Claimant Name</label>
          <input id="claimant" type="text" value="Aarav Sharma" />
        </div>
      </div>

      <div id="dropzone" class="dropzone">
        <strong>Drop evidence files here</strong> or click to browse<br />
        <span style="color:var(--muted);font-size:0.85rem;">Supports .txt, .md, .csv, .json, .eml, .pdf, .png, .jpg</span>
        <input id="fileInput" type="file" multiple class="hidden" />
      </div>

      <div id="fileList" style="margin-top:10px;color:var(--muted);font-size:0.85rem;">No files selected.</div>

      <div class="row">
        <div style="display:flex;gap:16px;flex-wrap:wrap;align-items:center;">
          <label style="display:flex;align-items:center;gap:8px;margin:0;color:var(--text);">
            <input id="redactPii" type="checkbox" checked /> Redact PII (card numbers, phones, emails)
          </label>
          <label style="display:flex;align-items:center;gap:8px;margin:0;color:var(--text);">
            <input id="useGemini" type="checkbox" /> Use Gemini AI Extraction
          </label>
        </div>
        <button id="runBtn" disabled>Run Audit &amp; Build Packet</button>
      </div>
    </div>

    <div id="results" class="card hidden">
      <div class="row" style="margin-top:0;">
        <div>
          <span id="statusBadge" class="badge"></span>
          <strong id="scoreText" style="margin-left:8px;"></strong>
          <span id="totalText" style="margin-left:12px;color:var(--muted);"></span>
        </div>
        <div style="display:flex;gap:8px;">
          <button id="dlMd" class="secondary">Download .md</button>
          <button id="dlJson" class="secondary">Download .json</button>
        </div>
      </div>
      <h3 style="margin-top:18px;">Audit Findings</h3>
      <ul id="findingsList" style="padding-left:18px;"></ul>
      <h3>Generated Evidence Packet</h3>
      <pre id="mdPreview"></pre>
    </div>
  </div>

  <script>
    const dropzone = document.getElementById("dropzone");
    const fileInput = document.getElementById("fileInput");
    const fileList = document.getElementById("fileList");
    const runBtn = document.getElementById("runBtn");
    let selectedFiles = [];
    let lastResult = null;

    function updateFiles(files) {
      selectedFiles = Array.from(files);
      fileList.textContent = selectedFiles.length
        ? selectedFiles.map(f => f.name).join(", ")
        : "No files selected.";
      runBtn.disabled = selectedFiles.length === 0;
    }

    dropzone.onclick = () => fileInput.click();
    fileInput.onchange = (e) => updateFiles(e.target.files);
    dropzone.ondragover = (e) => { e.preventDefault(); dropzone.classList.add("drag"); };
    dropzone.ondragleave = () => dropzone.classList.remove("drag");
    dropzone.ondrop = (e) => {
      e.preventDefault();
      dropzone.classList.remove("drag");
      updateFiles(e.dataTransfer.files);
    };

    function toBase64(file) {
      return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result.split(",")[1] || "");
        reader.onerror = reject;
        reader.readAsDataURL(file);
      });
    }

    runBtn.onclick = async () => {
      runBtn.disabled = true;
      runBtn.textContent = "Auditing...";
      try {
        const encoded = await Promise.all(selectedFiles.map(async f => ({
          name: f.name,
          content_base64: await toBase64(f),
        })));
        const resp = await fetch("/api/audit", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            claim_type: document.getElementById("claimType").value,
            claimant_name: document.getElementById("claimant").value || "Claimant",
            redact_pii: document.getElementById("redactPii").checked,
            use_gemini: document.getElementById("useGemini").checked,
            files: encoded,
          }),
        });
        const data = await resp.json();
        lastResult = data;
        document.getElementById("results").classList.remove("hidden");
        const badge = document.getElementById("statusBadge");
        badge.textContent = data.report.is_submission_ready ? "READY" : "NEEDS ATTENTION";
        badge.className = "badge " + (data.report.is_submission_ready ? "READY" : "CRITICAL");
        document.getElementById("scoreText").textContent = `Score: ${data.report.readiness_score}/100`;
        document.getElementById("totalText").textContent = `Total: ${data.report.currency} ${data.report.total_claimed_amount.toFixed(2)}`;
        const ul = document.getElementById("findingsList");
        ul.innerHTML = "";
        for (const f of data.report.findings) {
          const li = document.createElement("li");
          li.innerHTML = `<span class="badge ${f.severity}">${f.severity}</span> <strong>${f.title}</strong> — ${f.detail}`;
          ul.appendChild(li);
        }
        document.getElementById("mdPreview").textContent = data.markdown;
      } finally {
        runBtn.disabled = false;
        runBtn.textContent = "Run Audit & Build Packet";
      }
    };

    function downloadFile(name, text, type) {
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([text], { type }));
      a.download = name;
      a.click();
    }
    document.getElementById("dlMd").onclick = () => lastResult && downloadFile("evidence_packet.md", lastResult.markdown, "text/markdown");
    document.getElementById("dlJson").onclick = () => lastResult && downloadFile("audit_report.json", JSON.stringify(lastResult.report, null, 2), "application/json");
  </script>
</body>
</html>
"""


def process_audit_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Process an uploaded file payload and return report + markdown."""
    claim_type = ClaimType(payload.get("claim_type", "airline_delay"))
    claimant_name = str(payload.get("claimant_name") or "Claimant")
    redact = bool(payload.get("redact_pii", False))
    use_gemini = bool(payload.get("use_gemini", False))
    files = payload.get("files") or []

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for item in files:
            safe_name = Path(str(item["name"])).name
            raw_bytes = base64.b64decode(str(item["content_base64"]))
            (tmp_dir / safe_name).write_bytes(raw_bytes)

        docs = ingest_directory(tmp_dir)
        extractor: Extractor = GeminiExtractor() if use_gemini else HeuristicExtractor()
        facts = [extractor.extract(d) for d in docs]
        report = run_audit(facts, claim_type, claimant_name=claimant_name)
        markdown = render_markdown_packet(report, redact=redact)
        report_dict = report.to_dict()
        if redact:
            report_dict = json.loads(redact_pii(json.dumps(report_dict)))
        return {"report": report_dict, "markdown": markdown}


class _ClaimPackHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path in ("/", "/index.html"):
            body = _HTML_PAGE.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802
        if self.path == "/api/audit":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode("utf-8"))
                result = process_audit_payload(payload)
                body = json.dumps(result).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except Exception as exc:
                err = json.dumps({"error": str(exc)}).encode("utf-8")
                self.send_response(HTTPStatus.BAD_REQUEST)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(err)))
                self.end_headers()
                self.wfile.write(err)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


def serve_web_ui(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Start the local ClaimPack Web UI server."""
    server = ThreadingHTTPServer((host, port), _ClaimPackHandler)
    print(f"[ClaimPack] Web UI running at http://{host}:{port} (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
