"""Multi-format document ingestion (text, PDF, and image OCR/Vision) for ClaimPack."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import urllib.request
from pathlib import Path

from .models import EvidenceDocument

TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".json", ".eml", ".log"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


def _read_pdf_text(path: Path) -> str:
    try:
        from pypdf import PdfReader  # type: ignore[import-not-found]
    except ImportError:
        return (
            f"[PDF file '{path.name}' detected; install `pip install claimpack[ocr]` "
            "to extract embedded PDF text.]"
        )

    reader = PdfReader(str(path))
    pages = [page.extract_text() or "" for page in reader.pages]
    return "\n".join(pages).strip()


def _read_image_via_vision_api(path: Path, api_key: str) -> str | None:
    mime_map = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }
    mime = mime_map.get(path.suffix.lower(), "image/png")
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    payload = json.dumps({
        "model": "gpt-4o-mini",
        "temperature": 0,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": "Transcribe all visible text, dates, amounts, and reference IDs from this receipt or document verbatim.",
                    },
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{b64}"},
                    },
                ],
            }
        ],
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        return str(body["choices"][0]["message"]["content"]).strip()
    except Exception:
        return None


def _read_image_text(path: Path, *, use_vision: bool = False) -> str:
    # 1. Try local Tesseract OCR if Pillow + pytesseract are installed
    try:
        from PIL import Image  # type: ignore[import-not-found]
        import pytesseract  # type: ignore[import-not-found]

        with Image.open(path) as img:
            text = pytesseract.image_to_string(img).strip()
            if text:
                return text
    except ImportError:
        pass
    except Exception:
        pass

    # 2. Try optional Vision API if enabled and key is configured
    api_key = os.getenv("OPENAI_API_KEY", "")
    if use_vision and api_key:
        vision_text = _read_image_via_vision_api(path, api_key)
        if vision_text:
            return vision_text

    return (
        f"[Image file '{path.name}' indexed; install `pip install claimpack[ocr]` "
        "or pass --use-llm with OPENAI_API_KEY to transcribe text.]"
    )


def ingest_directory(input_dir: str | Path, *, use_vision: bool = False) -> list[EvidenceDocument]:
    """Read all supported evidence files from a directory, sorted by filename."""
    root = Path(input_dir)
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Evidence directory not found: {root}")

    documents: list[EvidenceDocument] = []
    for path in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if not path.is_file() or path.name.startswith("."):
            continue

        ext = path.suffix.lower()
        if ext in TEXT_EXTENSIONS:
            raw_text = path.read_text(encoding="utf-8", errors="replace").strip()
        elif ext == ".pdf":
            raw_text = _read_pdf_text(path)
        elif ext in IMAGE_EXTENSIONS:
            raw_text = _read_image_text(path, use_vision=use_vision)
        else:
            continue

        doc_id = hashlib.sha256(f"{path.name}:{len(raw_text)}".encode("utf-8")).hexdigest()[:10]
        documents.append(
            EvidenceDocument(
                doc_id=doc_id,
                filename=path.name,
                filepath=str(path.resolve()),
                extension=ext,
                raw_text=raw_text,
                size_bytes=path.stat().st_size,
            )
        )

    return documents
