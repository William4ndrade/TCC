from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Optional


sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import openpyxl

from utils.analyzer import extract_section_verdicts


BENCHMARK_DIR = Path("data/BSI_MC_2024_2")
ANALISES_DIR = BENCHMARK_DIR / "análises"
FINAIS_DIR = BENCHMARK_DIR / "finais"


COL_ITEM = 0
COL_SIM = 2
COL_NAO = 3
COL_PAR = 4


_SECTION_MAP = {
    "identificacao": "identificacao",
    "ementa": "ementa",
    "justificativa": "justificativa",
    "objetivos": "objetivos",
    "programa": "programa",
    "metodologia": "metodologia",
    "avaliacao": "avaliacao",
    "bibliografia": "bibliografia",
}


_SEVERITY = {"nao_conforme": 2, "parcialmente": 1, "de_acordo": 0}
_INV_SEVERITY = {v: k for k, v in _SEVERITY.items()}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    return s.lower().strip()


def _item_to_canonical(item_text: str) -> Optional[str]:
    n = _norm(item_text)


    if re.search(r"\bbibliografia\b", n):
        return "bibliografia"
    for key, canonical in _SECTION_MAP.items():
        if re.search(rf"\b{re.escape(key)}\b", n):
            return canonical
    return None


_SKIP_SHEETS = {"modelo", "template", "exemplo", "instruções", "instrucoes"}


def parse_xlsx(path: Path) -> dict:
    wb = openpyxl.load_workbook(path, data_only=True)
    out: dict[str, dict[str, str]] = {}

    for sheet_name in wb.sheetnames:
        if _norm(sheet_name) in _SKIP_SHEETS:
            continue
        ws = wb[sheet_name]
        verdicts: dict[str, str] = {}
        for row in ws.iter_rows(min_row=8, values_only=True):
            if not row or not row[COL_ITEM]:
                continue
            item = str(row[COL_ITEM]).strip()
            if item.lower() == "item":
                continue
            canonical = _item_to_canonical(item)
            if not canonical:
                continue

            sim = bool(str(row[COL_SIM] or "").strip())
            nao = bool(str(row[COL_NAO] or "").strip())
            par = bool(str(row[COL_PAR] or "").strip())
            if nao:
                label = "nao_conforme"
            elif par:
                label = "parcialmente"
            elif sim:
                label = "de_acordo"
            else:
                continue

            prev = verdicts.get(canonical)
            if prev is None or _SEVERITY[label] > _SEVERITY[prev]:
                verdicts[canonical] = label
        if verdicts:
            out[sheet_name] = verdicts
    return out


def merge_analysts(*per_analyst: dict) -> dict:
    merged: dict[str, dict[str, str]] = defaultdict(dict)
    for per in per_analyst:
        for code, sections in per.items():
            for sec, label in sections.items():
                prev = merged[code].get(sec)
                if prev is None or _SEVERITY[label] > _SEVERITY[prev]:
                    merged[code][sec] = label
    return dict(merged)


def run_analyze_live(
    plano_path: Path,
    *,
    base_url: str = "http://localhost:5000",
    check_links: bool = False,
    timeout: float = 300.0,
    subject: Optional[str] = None,
    return_details: bool = False,
    mode: str = "text",
    semester: Optional[str] = None,
    course: Optional[str] = None,
    no_cache: bool = False,
):
    import requests

    url = f"{base_url}/api/analyze"
    params = {"check_links": "true"} if check_links else {}
    with open(plano_path, "rb") as fh:
        files = {"file": (plano_path.name, fh, "application/pdf")}
        data = {"mode": mode}
        if subject:
            data["subject"] = subject


        if semester:
            data["semester"] = semester
        if course:
            data["course"] = course


        if no_cache:
            data["no_cache"] = "1"
        r = requests.post(
            url, files=files, data=data, params=params, stream=True, timeout=timeout,
        )
        r.raise_for_status()
        chunks: list[str] = []
        completed = False
        details = {}


        info = {}
        for line in r.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data:"):
                continue
            try:
                evt = json.loads(line[len("data:"):].strip())
            except json.JSONDecodeError:
                continue
            if evt.get("type") == "token":
                chunks.append(evt.get("content", ""))
            elif evt.get("type") == "info":
                info = evt
            elif evt.get("type") == "result":
                details = evt
            elif evt.get("type") == "done":
                completed = True
                break
            elif evt.get("type") == "error":
                raise RuntimeError(f"analyze error: {evt.get('message')}")
        if not completed:
            raise RuntimeError("Stream interrompido antes de done")
        markdown = "".join(chunks)
        return {"markdown": markdown, **info, **details} if return_details else markdown


LABELS = ["de_acordo", "parcialmente", "nao_conforme"]


def compare(manual: dict, predicted: dict) -> dict:
    matrix = {t: Counter() for t in LABELS}
    per_section = defaultdict(lambda: {"total": 0, "hit": 0, "answered": 0})
    per_discipline = {}
    hit = total = answered = abstained = missing = 0
    for code, truth_map in manual.items():
        discipline = {"total": 0, "hit": 0, "answered": 0}
        for section, truth in truth_map.items():
            if truth not in LABELS:
                raise ValueError(f"Rótulo manual inválido: {code}/{section}/{truth}")
            pred = predicted.get(code, {}).get(section)
            if pred not in LABELS and pred != "nao_verificavel":
                pred = "sem_resposta"
            matrix[truth][pred] += 1
            total += 1
            per_section[section]["total"] += 1
            discipline["total"] += 1
            if pred in LABELS:
                answered += 1
                per_section[section]["answered"] += 1
                discipline["answered"] += 1
            elif pred == "nao_verificavel":
                abstained += 1
            else:
                missing += 1
            if pred == truth:
                hit += 1
                per_section[section]["hit"] += 1
                discipline["hit"] += 1
        per_discipline[code] = discipline
    per_class = {}
    for label in LABELS:
        tp = matrix[label][label]
        support = sum(matrix[label].values())
        fp = sum(matrix[t][label] for t in LABELS if t != label)
        fn = support - tp
        per_class[label] = {
            "support": support,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / support if support else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if support or fp else None,
        }
    problem_labels = ("parcialmente", "nao_conforme")
    tp = sum(matrix[t][p] for t in problem_labels for p in problem_labels)
    fp = sum(matrix["de_acordo"][p] for p in problem_labels)
    support = sum(sum(matrix[t].values()) for t in problem_labels)
    f1s = [m["f1"] for m in per_class.values() if m["f1"] is not None]
    return {
        "matrix": {t: dict(c) for t, c in matrix.items()},
        "per_section": dict(per_section), "per_discipline": per_discipline,
        "per_class": per_class,
        "problem_detection": {"tp": tp, "fp": fp, "missed_or_unanswered": support - tp,
                              "recall": tp / support if support else None,
                              "precision": tp / (tp + fp) if tp + fp else None},
        "overall": {"hit": hit, "total": total, "answered": answered,
                    "missing": missing, "abstained": abstained,
                    "accuracy": hit / total if total else 0.0,
                    "coverage": answered / total if total else 0.0,
                    "conditional_accuracy": hit / answered if answered else None,
                    "macro_f1": sum(f1s) / len(f1s) if f1s else None},
    }


def format_report(result: dict) -> str:
    out = []
    o = result["overall"]
    out.append(f"Cobertura: {o['answered']}/{o['total']}; ausentes: {o['missing']}; abstenções: {o['abstained']}")
    out.append(f"Concordância global: {o['hit']}/{o['total']} = {o['accuracy']:.1%}")
    out.append("")
    out.append("Por seção:")
    for sec, d in sorted(result["per_section"].items()):
        acc = d["hit"] / d["total"] if d["total"] else 0.0
        out.append(f"  {sec:16s} {d['hit']:3d}/{d['total']:3d}  {acc:.1%}")
    out.append("")
    out.append("Matriz (linhas=manual, colunas=LLM):")
    header = "          " + "  ".join(f"{lbl:12s}" for lbl in LABELS)
    out.append(header)
    for truth in LABELS:
        row = result["matrix"].get(truth, {})
        cells = "  ".join(f"{row.get(p, 0):12d}" for p in LABELS)
        out.append(f"  {truth:8s} {cells}")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description='Benchmark: compara os vereditos do LLM contra a revisão manual.')
    ap.add_argument(
        "--parse-only", action="store_true",
        help="Só parseia as planilhas e sai — útil pra sanity check.",
    )
    ap.add_argument(
        "--mapping", type=Path, default=Path("scripts/benchmark_mapping.json"),
        help="JSON {sheet_code: nome_do_pdf_em_finais}.",
    )
    ap.add_argument(
        "--base-url", default="http://localhost:5000",
        help="Base URL da API de analyze (default: servidor local).",
    )
    ap.add_argument(
        "--check-links", action="store_true",
        help="Ativa o link checker no /api/analyze (mais lento).",
    )
    ap.add_argument(
        "--out", type=Path, default=Path("out/benchmark.json"),
        help="Arquivo onde o resultado bruto é salvo.",
    )
    ap.add_argument(
        "--predictions", type=Path, default=None,
        help="Se fornecido, pula a chamada ao servidor e carrega predições desse JSON.",
    )
    ap.add_argument(
        "--sleep-between", type=float, default=1.0,
        help="Pausa em segundos entre chamadas consecutivas ao servidor.",
    )

    ap.add_argument("--end-to-end", action="store_true", help="Não fornecer subject; avaliar matcher também")
    ap.add_argument("--mode", choices=["text", "multimodal"], default="text")
    args = ap.parse_args()


    xlsx_files = sorted(p for p in ANALISES_DIR.glob("*.xlsx") if not p.name.startswith("~$"))
    if not xlsx_files:
        print(f"ERRO: Nenhum xlsx em {ANALISES_DIR}", file=sys.stderr)
        return 2
    per_analyst = []
    for p in xlsx_files:
        parsed = parse_xlsx(p)
        print(f"[parse] {p.name}: {len(parsed)} disciplinas")
        per_analyst.append(parsed)
    manual = merge_analysts(*per_analyst)
    print(f"[manual] {len(manual)} disciplinas agregadas (pior-caso)")

    if args.parse_only:

        for code, sections in sorted(manual.items()):
            print(f"  {code}: {len(sections)} seções")
        return 0

    mapping = json.loads(args.mapping.read_text(encoding="utf-8"))
    eligible = {code: truth for code, truth in manual.items() if code in mapping}
    if not eligible:
        raise ValueError("Nenhuma disciplina elegível com revisão manual e mapping")
    failures = {}
    runs = {}

    if args.predictions and args.predictions.exists():
        predicted = json.loads(args.predictions.read_text(encoding="utf-8"))
        print(f"[pred] {len(predicted)} disciplinas carregadas de {args.predictions}")
    else:
        if not args.mapping.exists():
            print(
                f"ERRO: mapping não encontrado em {args.mapping}. "
                f"Crie o JSON {sheet_code: pdf_name} ou use --predictions.",
                file=sys.stderr,
            )
            return 2
        mapping = json.loads(args.mapping.read_text(encoding="utf-8"))
        predicted = {}
        for code, entry in mapping.items():


            if isinstance(entry, str):
                pdf_name, subject = entry, None
            else:
                pdf_name = entry.get("file") or entry.get("pdf")
                subject = entry.get("subject")
            pdf_path = FINAIS_DIR / pdf_name
            if not pdf_path.exists():
                failures[code] = f"PDF ausente: {pdf_name}"
                print(f"[skip] {code}: {pdf_name} não existe")
                continue
            print(f"[run ] {code} → {pdf_name}" + (f"  [subject={subject}]" if subject else ""))
            t0 = time.time()
            try:
                response = run_analyze_live(
                    pdf_path,
                    base_url=args.base_url,
                    check_links=args.check_links,
                    subject=None if args.end_to_end else subject,
                    return_details=True, mode=args.mode,
                )
            except Exception as e:
                print(f"  erro: {e}")
                failures[code] = str(e)
                continue

            runs[code] = response
            if response.get("result"):
                verdicts = response["result"]["sections"]
            else:
                verdicts = extract_section_verdicts(response["markdown"])
            predicted[code] = {sec: v["label"] for sec, v in verdicts.items()}
            dt = time.time() - t0
            print(f"  {len(verdicts)} vereditos em {dt:.1f}s")
            time.sleep(args.sleep_between)


        args.out.parent.mkdir(parents=True, exist_ok=True)
        pred_path = args.out.with_name(args.out.stem + "_predictions.json")
        pred_path.write_text(json.dumps(predicted, indent=2, ensure_ascii=False))
        print(f"[save] predições → {pred_path}")


    result = compare(eligible, predicted)
    result["evaluation"] = {
        "mode": "end_to_end" if args.end_to_end else "known_subject",
        "input_mode": args.mode, "eligible": list(eligible), "failures": failures,
        "excluded_without_mapping": [c for c in manual if c not in eligible],
        "mapping_sha256": __import__("hashlib").sha256(args.mapping.read_bytes()).hexdigest(),
        "timestamp_utc": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
    }
    if runs:
        args.out.with_name(args.out.stem + "_runs.json").write_text(
            json.dumps(runs, indent=2, ensure_ascii=False), encoding="utf-8")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False))
    print(f"[save] resultado → {args.out}")
    print()
    print(format_report(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
