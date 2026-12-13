import json
import os
from typing import Optional


def read_file(filepath: str, *, ordenar: bool = True) -> str:
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"Arquivo não encontrado: {filepath}")

    ext = os.path.splitext(filepath)[1].lower()

    if ext == ".pdf":
        return _read_pdf(filepath, ordenar=ordenar)
    if ext == ".xlsx":
        return _read_xlsx(filepath)
    if ext == ".json":
        return _read_json(filepath)

    return _read_text(filepath)


def _read_pdf(filepath: str, *, ordenar: bool = True) -> str:
    document = read_document(filepath, ordenar=ordenar)
    if document["warnings"]:
        raise ValueError("Extração incompleta: " + "; ".join(document["warnings"]))
    return document["text"]


def read_document(filepath: str, *, ocr: bool = False, language: str = "por+eng",
                  ordenar: bool = True) -> dict:
    import hashlib
    from pathlib import Path

    path = Path(filepath)
    doc = {"text": "", "pages": [], "warnings": [],
           "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    if path.suffix.lower() != ".pdf":
        doc["text"] = read_file(filepath)
        return doc
    import fitz
    try:
        pdf = fitz.open(filepath)
    except (fitz.FileDataError, fitz.EmptyFileError) as exc:

        raise ValueError(f"PDF ilegível ou incompleto: {exc}") from exc
    with pdf:
        if pdf.needs_pass:
            raise ValueError("PDF protegido por senha")
        for number, page in enumerate(pdf, 1):
            text = page.get_text(sort=ordenar)
            used_ocr = False
            if not text.strip() and ocr:
                try:
                    tp = page.get_textpage_ocr(language=language, full=True)
                    text = page.get_text(textpage=tp, sort=ordenar)
                    used_ocr = True
                except Exception as exc:
                    doc["warnings"].append(f"Página {number}: OCR indisponível ({type(exc).__name__})")
            if not text.strip():
                doc["warnings"].append(f"Página {number}: sem texto extraível; requer leitura visual/OCR")
            links = [link["uri"] for link in page.get_links() if link.get("uri")]
            spans = []
            for block in page.get_text("dict").get("blocks", []):
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        spans.append({k: span[k] for k in ("text", "font", "flags", "bbox") if k in span})
            if links:
                text += "\nHyperlinks da página:\n" + "\n".join(dict.fromkeys(links))
            doc["pages"].append({"number": number, "text": text, "links": links,
                                 "spans": spans, "ocr": used_ocr})
        doc["text"] = "\n\n".join(f"[Página {p['number']}]\n{p['text']}" for p in doc["pages"])
    return doc


def _read_xlsx(filepath: str) -> str:
    from openpyxl import load_workbook

    wb = load_workbook(filepath, data_only=True, read_only=True)
    sections = []
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        rows_text = []
        for row in ws.iter_rows(values_only=True):
            cells = [
                str(c).strip() if c is not None else ""
                for c in row
            ]

            if any(cells):
                rows_text.append(" | ".join(cells))
        if rows_text:
            sections.append(f"[Planilha: {sheet_name}]\n" + "\n".join(rows_text))
    wb.close()
    return "\n\n".join(sections)


def _read_json(filepath: str) -> str:
    with open(filepath, "r", encoding="utf-8") as f:
        try:
            data = json.load(f)
            return json.dumps(data, ensure_ascii=False, indent=2)
        except json.JSONDecodeError:
            f.seek(0)
            return f.read()


def _read_text(filepath: str) -> str:
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            return f.read()
    except UnicodeDecodeError:
        with open(filepath, "r", encoding="latin-1") as f:
            return f.read()
