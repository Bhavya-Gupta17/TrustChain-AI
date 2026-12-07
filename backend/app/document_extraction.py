"""Deterministic text-PDF field extraction for the VERITAS demo.

This module deliberately does not guess missing values. OCR is not included;
scanned/image-only PDFs return a clear extraction error.
"""
import re, os, json, hashlib, shutil, importlib.util, urllib.request, urllib.error
from io import BytesIO
from pypdf import PdfReader

MAX_PDF_BYTES = 12 * 1024 * 1024


def pdf_to_text(data: bytes) -> str:
    return pdf_to_text_ex(data)[0]


def pdf_to_text_ex(data: bytes):
    """Return (text, method, sha256). method is 'text-layer' or 'ocr'."""
    if len(data) > MAX_PDF_BYTES:
        raise ValueError("PDF exceeds the 12 MB demo upload limit")
    if not data.startswith(b"%PDF"):
        raise ValueError("Please upload a valid PDF document")
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise ValueError("Password-protected PDFs are not supported")
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Could not read PDF: {exc}") from exc
    method = "text-layer"
    if len(text.strip()) < 20:
        text = _ocr_pdf(data)
        method = "ocr"
    if len(text.strip()) < 20:
        raise ValueError("No readable text found. For scanned PDFs, install Tesseract OCR and the optional Python packages listed in README.md.")
    return text[:100_000], method, hashlib.sha256(data).hexdigest()


def _ocr_pdf(data: bytes) -> str:
    """Optional OCR fallback. Requires pypdfium2, pytesseract, Pillow and Tesseract binary."""
    try:
        import pypdfium2 as pdfium
        import pytesseract
        doc = pdfium.PdfDocument(data)
        pages = []
        for page in doc:
            bitmap = page.render(scale=2)
            pages.append(pytesseract.image_to_string(bitmap.to_pil()))
        return "\n".join(pages)
    except ImportError:
        return ""
    except Exception as exc:
        raise ValueError(f"OCR could not process this scanned PDF: {exc}") from exc


def _find(patterns, text, flags=re.I | re.M):
    """Try patterns in priority order. Returns (value, snippet, confidence) or (None, None, 0).
    Confidence reflects how explicit the match was: first (labelled) pattern 0.95, fallbacks 0.70."""
    for rank, pattern in enumerate(patterns):
        match = re.search(pattern, text, flags)
        if match:
            line_start = text.rfind("\n", 0, match.start()) + 1
            line_end = text.find("\n", match.end())
            snippet = text[line_start: line_end if line_end != -1 else len(text)].strip()[:120]
            return match.group(1).strip().rstrip(".,;:"), snippet, (0.95 if rank == 0 else 0.70)
    return None, None, 0.0


def _num(raw):
    return float(raw.replace(",", "")) if raw else None


def extract_fields(text: str, doc_type: str, source_id: str, method: str = "text-layer", file_sha256: str = None) -> dict:
    ocr_penalty = 0.15 if method == "ocr" else 0.0
    conf, snips = {}, {}

    def grab(name, patterns, transform=lambda v: v):
        value, snippet, c = _find(patterns, text)
        if value is not None:
            conf[name] = round(max(0.0, c - ocr_penalty), 2)
            snips[name] = snippet
            return transform(value)
        return None

    vendor = grab("vendor", [
        r"(?:vendor|supplier|seller|billed\s+by)\s*[:#-]\s*([^\n]{2,90})",
        r"(?:from)\s*[:#-]\s*([^\n]{2,90})",
    ])
    number_patterns = ([
        r"(?:invoice\s*(?:no|number|#)|inv\s*no)\s*[:#-]\s*([A-Z0-9/-]{3,40})",
        r"(?:document\s*(?:no|number))\s*[:#-]\s*([A-Z0-9/-]{3,40})",
    ] if doc_type == "invoice" else [
        r"(?:purchase\s*order|PO)\s*(?:no|number|#)\s*[:#-]\s*([A-Z0-9/-]{3,40})",
        r"(?:goods\s*receipt|GRN?)\s*(?:no|number|#)\s*[:#-]\s*([A-Z0-9/-]{3,40})",
        r"(?:vendor\s*id|document\s*(?:no|number))\s*[:#-]\s*([A-Z0-9/-]{3,40})",
    ])
    document_number = grab("document_number", number_patterns)
    # Priority-ordered; word boundary stops "Subtotal" being read as "Total".
    amount = grab("amount", [
        r"(?:grand\s+total|total\s+amount|invoice\s+total|net\s+payable)\s*[:=]?\s*(?:INR|Rs\.?|\u20b9)?\s*([0-9][0-9,]*(?:\.\d{1,2})?)",
        r"(?<![A-Za-z])total\s*[:=]?\s*(?:INR|Rs\.?|\u20b9)?\s*([0-9][0-9,]*(?:\.\d{1,2})?)",
        r"(?:INR|Rs\.?|\u20b9)\s*([0-9][0-9,]*(?:\.\d{1,2})?)\s*(?:only)?",
    ], _num)
    currency = "INR" if re.search(r"\bINR\b|Rs\.?|\u20b9", text, re.I) else "USD" if re.search(r"\bUSD\b|\$", text) else "INR"
    date = grab("date", [r"(?:invoice\s+date|PO\s+date|received\s+date|date)\s*[:#-]\s*([0-9]{1,2}[/-][0-9]{1,2}[/-][0-9]{2,4}|[0-9]{4}-[0-9]{2}-[0-9]{2})"])
    received_quantity = grab("received_quantity", [r"(?:received\s+quantity|quantity\s+received|qty\s+received)\s*[:=]\s*([0-9][0-9,]*(?:\.\d+)?)"], _num)
    quantity = grab("quantity", [r"(?<!received )(?:ordered\s+quantity|quantity\s+ordered|order\s+quantity|quantity)\s*[:=]\s*([0-9][0-9,]*(?:\.\d+)?)"], _num)
    if doc_type == "goods_receipt":
        if quantity is None and received_quantity is not None:
            quantity = received_quantity
        if received_quantity is None and quantity is not None:
            received_quantity, conf["received_quantity"], snips["received_quantity"] = quantity, conf.get("quantity", 0.7), snips.get("quantity")
    po_ref = grab("purchase_order", [r"(?:PO\s*(?:ref(?:erence)?|no|number)|purchase\s*order)\s*[:#-]\s*([A-Z0-9/-]{3,40})"]) if doc_type in ("invoice", "goods_receipt") else None
    return {
        "source_id": source_id,
        "source_type": doc_type if doc_type in ("invoice", "purchase_order", "goods_receipt", "vendor_record") else "purchase_order",
        "vendor": vendor,
        "document_number": document_number,
        "amount": amount,
        "currency": currency,
        "date": date,
        "quantity": quantity,
        "received_quantity": received_quantity,
        "purchase_order": po_ref,
        "raw_text": text[:4000],
        "source_locator": f"uploaded PDF \u00b7 {source_id}",
        "field_confidence": conf,
        "field_snippets": snips,
        "file_sha256": file_sha256,
        "extraction_method": method,
    }


def enrich_with_optional_llm(record: dict, text: str, doc_type: str) -> tuple[dict, str]:
    """Use an OpenAI-compatible endpoint only when configured; never overwrite regex evidence."""
    key = os.getenv("VERITAS_LLM_API_KEY")
    if not key:
        return record, "labelled-pattern extraction"
    base = os.getenv("VERITAS_LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = os.getenv("VERITAS_LLM_MODEL", "gpt-4o-mini")
    prompt = ("Extract only explicitly stated fields from this document. Do not infer or calculate. "
              "Return JSON with vendor, document_number, amount, currency, date, quantity, received_quantity, purchase_order. "
              "Unknown fields must be null. Document type: " + doc_type + "\nDOCUMENT TEXT:\n" + text[:14000])
    payload = json.dumps({"model": model, "temperature": 0, "response_format": {"type": "json_object"},
                          "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request(base + "/chat/completions", data=payload,
             headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            body = json.loads(response.read().decode())
        candidate = json.loads(body["choices"][0]["message"]["content"])
        allowed = {"vendor", "document_number", "amount", "currency", "date", "quantity", "received_quantity", "purchase_order"}
        for field in allowed:
            if record.get(field) is None and candidate.get(field) is not None:
                value = candidate[field]
                # Only accept a proposed value if its string form appears in the source text.
                if str(value).casefold() in text.casefold():
                    record[field] = value
                    record.setdefault("field_confidence", {})[field] = 0.70
                    record.setdefault("field_snippets", {})[field] = "LLM-proposed; value found verbatim in source text"
        return record, "labelled patterns + optional LLM (only source-grounded missing fields)"
    except Exception:
        return record, "labelled-pattern extraction (LLM unavailable; deterministic fallback used)"


def ocr_available() -> bool:
    return bool(importlib.util.find_spec("pypdfium2") and importlib.util.find_spec("pytesseract") and shutil.which("tesseract"))
