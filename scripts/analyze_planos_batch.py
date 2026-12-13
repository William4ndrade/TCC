from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import logging
import os
import re
import sys
import time
from typing import Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

PLANOS_DIR = os.path.join(ROOT, "data", "planos_ufu")


SKIP_FILES = {
    "facom43604_gerencia_de_projetos-_ronaldo.pdf",
    "gsi034_pdsi1.pdf",
    "gsi035_-_auditoria_e_seguranca_da_informacao.pdf",
}

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)-5s %(message)s",
)
log = logging.getLogger("batch")


def parse_sse_stream(body: bytes) -> list[dict]:
    events: list[dict] = []
    for raw in body.split(b"\n\n"):
        line = raw.strip()
        if not line.startswith(b"data:"):
            continue
        try:
            events.append(json.loads(line[len(b"data:"):].strip()))
        except json.JSONDecodeError:
            continue
    return events


def collect_markdown(events: list[dict]) -> str:
    return "".join(e.get("content", "") for e in events if e.get("type") == "token")


def first_event(events: list[dict], etype: str) -> Optional[dict]:
    for e in events:
        if e.get("type") == etype:
            return e
    return None


_STATUS_FROM_VERDICTS = {
    ("de_acordo",): "Aprovado",
    ("parcialmente",): "Aprovado com Ressalvas",
    ("nao_conforme",): "Reprovado",
}

_VERDICT_DISPLAY = {
    "de_acordo": "✅ De acordo",
    "parcialmente": "⚠️ Parcialmente",
    "nao_conforme": "❌ Não conforme",
}

_SECTIONS = [
    ("identificacao", "Identificação"),
    ("ementa", "Ementa"),
    ("justificativa", "Justificativa"),
    ("objetivos", "Objetivos"),
    ("programa", "Programa"),
    ("metodologia", "Metodologia"),
    ("avaliacao", "Avaliação"),
    ("bibliografia", "Bibliografia"),
]


def derive_status(verdicts: dict) -> str:
    labels = {v.get("label") for v in verdicts.values()}
    if not labels:
        return "Sem veredito"
    if "nao_verificavel" in labels:
        return "Revisão necessária"
    if "nao_conforme" in labels:
        return "Reprovado"
    if "parcialmente" in labels:
        return "Aprovado com Ressalvas"
    if labels == {"de_acordo"}:
        return "Aprovado"
    return "Indefinido"


def extract_desconformidades(markdown: str) -> str:
    if not markdown:
        return ""
    m = re.search(
        r"^##\s*Desconformidades\s*\n(.+?)(?=^##\s|\Z)",
        markdown,
        flags=re.IGNORECASE | re.MULTILINE | re.DOTALL,
    )
    if not m:
        return ""
    body = m.group(1).strip()
    return body


def extract_resumo(markdown: str) -> str:
    if not markdown:
        return ""
    m = re.search(
        r"^##\s*Resumo\s+Executivo\s*\n(.+?)(?=^##\s|\Z)",
        markdown,
        flags=re.IGNORECASE | re.MULTILINE | re.DOTALL,
    )
    return m.group(1).strip() if m else ""


def list_planos() -> list[str]:
    files = sorted(
        f for f in os.listdir(PLANOS_DIR) if f.lower().endswith(".pdf") and f not in SKIP_FILES
    )
    return [os.path.join(PLANOS_DIR, f) for f in files]


def write_excel(rows: list[dict], path: str) -> None:
    wb = Workbook()


    ws = wb.active
    ws.title = "Resumo"
    headers = ["#", "Plano", "Ficha pareada", "Status", "Erro"] + [
        d for _, d in _SECTIONS
    ]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="305496")
        cell.alignment = Alignment(horizontal="center", vertical="center")

    status_color = {
        "Aprovado": "C6EFCE",
        "Aprovado com Ressalvas": "FFEB9C",
        "Reprovado": "FFC7CE",
        "Erro": "D9D9D9",
        "Sem veredito": "D9D9D9",
        "Indefinido": "D9D9D9",
    }
    cell_color = {
        "de_acordo": "C6EFCE",
        "parcialmente": "FFEB9C",
        "nao_conforme": "FFC7CE",
    }

    for idx, r in enumerate(rows, 1):
        verdicts = r.get("verdicts") or {}
        line = [
            idx,
            r["plano"],
            r.get("ficha_pareada", "—"),
            r.get("status", "—"),
            r.get("error", "") or "",
        ]
        for canonical, _ in _SECTIONS:
            v = verdicts.get(canonical)
            line.append(_VERDICT_DISPLAY.get(v["label"], "—") if v else "—")
        ws.append(line)
        row_idx = ws.max_row

        status_cell = ws.cell(row=row_idx, column=4)
        if status_cell.value in status_color:
            status_cell.fill = PatternFill("solid", fgColor=status_color[status_cell.value])

        for col_offset, (canonical, _) in enumerate(_SECTIONS):
            v = verdicts.get(canonical)
            if v and v["label"] in cell_color:
                ws.cell(row=row_idx, column=6 + col_offset).fill = PatternFill(
                    "solid", fgColor=cell_color[v["label"]]
                )


    widths = [4, 55, 50, 22, 30] + [22] * len(_SECTIONS)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"


    ws2 = wb.create_sheet("Detalhe")
    headers2 = ["Plano", "Status", "Resumo Executivo", "Desconformidades / Erro"]
    ws2.append(headers2)
    for cell in ws2[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="305496")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for r in rows:
        body = r.get("error") or r.get("desconformidades") or ""
        ws2.append([
            r["plano"],
            r.get("status", "—"),
            r.get("resumo", ""),
            body,
        ])
        row_idx = ws2.max_row
        for col in range(1, 5):
            ws2.cell(row=row_idx, column=col).alignment = Alignment(
                wrap_text=True, vertical="top"
            )
        status_cell = ws2.cell(row=row_idx, column=2)
        if status_cell.value in status_color:
            status_cell.fill = PatternFill("solid", fgColor=status_color[status_cell.value])

    for i, w in enumerate([55, 22, 60, 80], 1):
        ws2.column_dimensions[get_column_letter(i)].width = w
    ws2.freeze_panes = "A2"

    wb.save(path)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0, help="0 = todos")
    parser.add_argument("--provider", default="openai")
    parser.add_argument("--model", default="gpt-5.4-nano")
    args = parser.parse_args()


    log.info("inicializando app Flask…")
    from app import app, registry, agent_state

    log.info("provider atual: %s, model: %s", registry.current_id, agent_state.get().get("current_model"))
    if registry.current_id != args.provider:
        registry.set_current(args.provider)
        agent_state.update(current_provider=args.provider)
        log.info("provider trocado para %s", args.provider)
    if args.model and agent_state.get().get("current_model") != args.model:
        agent_state.update(current_model=args.model)
        log.info("model trocado para %s", args.model)

    planos = list_planos()
    if args.limit > 0:
        planos = planos[: args.limit]
    log.info("vai analisar %d planos", len(planos))

    out_dir = os.path.join(ROOT, "out")
    os.makedirs(out_dir, exist_ok=True)
    relatorios_dir = os.path.join(out_dir, "relatorios")
    os.makedirs(relatorios_dir, exist_ok=True)

    from utils.analyzer import extract_section_verdicts

    rows: list[dict] = []
    client = app.test_client()
    t0 = time.perf_counter()

    for i, path in enumerate(planos, 1):
        fname = os.path.basename(path)
        log.info("[%2d/%d] %s", i, len(planos), fname)
        row: dict = {"plano": fname}
        try:
            with open(path, "rb") as f:
                resp = client.post(
                    "/api/analyze",
                    data={"file": (f, fname)},
                    content_type="multipart/form-data",
                    buffered=True,
                )
            if resp.status_code != 200:
                row["status"] = "Erro"
                err_body = resp.get_data(as_text=True)[:500]
                row["error"] = f"HTTP {resp.status_code}: {err_body}"
                log.error("  -> %s", row["error"])
                rows.append(row)
                continue

            events = parse_sse_stream(resp.data)
            error = first_event(events, "error")
            if error or not first_event(events, "done"):
                raise RuntimeError(error.get("message", "Falha na análise") if error else "Stream incompleto")
            info = first_event(events, "info") or {}
            row["ficha_pareada"] = info.get("subject", "—")
            md = collect_markdown(events)


            slug = re.sub(r"[^a-z0-9]+", "_", fname.lower()).strip("_")[:80]
            md_path = os.path.join(relatorios_dir, f"{slug}.md")
            with open(md_path, "w", encoding="utf-8") as out:
                out.write(f"# {fname}\n\n")
                out.write(f"**Ficha pareada:** {row['ficha_pareada']}\n\n")
                out.write(md)

            structured = first_event(events, "result") or {}
            verdicts = structured.get("result", {}).get("sections") or extract_section_verdicts(md)
            row["analysis_id"] = structured.get("analysis_id")
            row["verdicts"] = verdicts
            row["status"] = derive_status(verdicts)
            row["resumo"] = extract_resumo(md)
            row["desconformidades"] = extract_desconformidades(md)
            log.info(
                "  -> ficha=%s | status=%s | %d vereditos",
                row["ficha_pareada"], row["status"], len(verdicts),
            )
        except Exception as e:
            row["status"] = "Erro"
            row["error"] = str(e)
            log.exception("  -> exceção")
        rows.append(row)

    dt_total = time.perf_counter() - t0

    timestamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    xlsx_path = os.path.join(out_dir, f"analise_planos_{timestamp}.xlsx")
    write_excel(rows, xlsx_path)
    log.info("Excel: %s (gerado em %.1fs total)", xlsx_path, dt_total)
    log.info("Markdown individual: %s/", relatorios_dir)


if __name__ == "__main__":
    main()
