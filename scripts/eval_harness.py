from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.benchmark import (
    ANALISES_DIR,
    FINAIS_DIR,
    merge_analysts,
    parse_xlsx,
    run_analyze_live,
)
from utils.eval_metrics import (
    accuracy,
    aggregate,
    bootstrap_ci,
    cohens_kappa,
    flatten,
    majority_vote,
    mcnemar,
    problem_detection,
    repeat_stability,
    summarize,
)
from utils.run_manifest import code_fingerprint


def load_manual(mapping_path: Optional[Path] = None) -> tuple[dict, dict]:


    files = sorted(p for p in ANALISES_DIR.glob("*.xlsx") if not p.name.startswith("~$"))
    if not files:
        raise FileNotFoundError(f"Nenhuma planilha de revisão manual em {ANALISES_DIR}")
    manual = merge_analysts(*(parse_xlsx(path) for path in files))
    if mapping_path is None:
        return manual, {}
    mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
    eligible = {code: truth for code, truth in manual.items() if code in mapping}
    if not eligible:
        raise ValueError("Nenhuma disciplina com revisão manual e entrada no mapping")
    return eligible, mapping


def _provenance(**extra) -> dict:
    return {"timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "code": code_fingerprint(), **extra}


def _pct(value: Optional[float]) -> str:
    return "  n/a " if value is None else f"{value:6.1%}"


def format_summary(label: str, summary: dict, *, binario: bool = True) -> str:
    ci = summary["accuracy_ci_document"]
    naive = summary["accuracy_ci_item_naive"]
    baseline = summary["majority_baseline"]
    detection = summary["problem_detection"]
    lines = [
        f"=== {label} ===",
        f"Itens: {summary['n_items']} vereditos em {summary['n_documents']} planos",
        f"Acurácia:            {_pct(summary['accuracy'])}"
        f"   IC95 por plano [{_pct(ci['low'])},{_pct(ci['high'])} ]",
        f"Piso trivial ({baseline['label']}): {_pct(baseline['accuracy'])}"
        f"   ganho: {_pct(summary['lift_over_baseline'])}"
        f"   supera o piso no IC: {'sim' if summary['beats_baseline_ci'] else 'NÃO'}",
        f"Kappa de Cohen:      {summary['cohens_kappa']:6.3f}"
        if summary["cohens_kappa"] is not None else "Kappa de Cohen:        n/a",
        f"Cobertura:           {_pct(summary['coverage'])}"
        f"   abstenções: {summary['abstentions']}   sem resposta: {summary['missing']}",
        f"Acurácia condicional:{_pct(summary['selective_accuracy'])}",
        f"Detecção de problema: recall {_pct(detection['recall'])}"
        f"  precisão {_pct(detection['precision'])}"
        f"  (tp={detection['tp']} fp={detection['fp']} fn={detection['fn']})",
        f"IC ingênuo por veredito [{_pct(naive['low'])},{_pct(naive['high'])} ]"
        " — subestima a incerteza, reportado só para contraste",
        "",
        "Por seção:",
    ]
    for section, data in summary["per_section"].items():
        lines.append(f"  {section:16s} {data['hit']:3d}/{data['total']:3d} {_pct(data['accuracy'])}")
    lines.append("")
    lines.append("Matriz (linhas=manual, colunas=sistema):")
    columns = sorted({column for row in summary["confusion"].values() for column in row})
    lines.append("           " + " ".join(f"{c:>14s}" for c in columns))
    for truth, row in summary["confusion"].items():
        lines.append(f"  {truth:9s}" + " ".join(f"{row.get(c, 0):>14d}" for c in columns))


    esperadas = ({"de_acordo", "nao_conforme"} if "parcialmente" not in
                 summary["observed_truth_classes"] and binario else
                 {"de_acordo", "parcialmente", "nao_conforme"})
    missing = sorted(esperadas - set(summary["observed_truth_classes"]))
    if missing:
        lines.append("")
        lines.append(f"AVISO: classe(s) ausente(s) no ground truth: {', '.join(missing)}."
                     " Métricas dessas classes não são estimáveis.")
    return "\n".join(lines)


def cmd_report(args) -> int:
    manual, _ = load_manual(args.mapping)
    predicted = json.loads(args.predictions.read_text(encoding="utf-8"))
    items = flatten(manual, predicted, collapse_partial=not args.tres_classes)
    summary = summarize(items, resamples=args.resamples, seed=args.seed)
    summary["provenance"] = _provenance(
        predictions=str(args.predictions),
        predictions_sha256=hashlib.sha256(args.predictions.read_bytes()).hexdigest())
    print(format_summary(args.predictions.stem, summary, binario=not args.tres_classes))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\n[save] {args.out}")
    return 0


def cmd_sweep(args) -> int:
    manual, _ = load_manual(args.mapping)
    rows, summaries = [], {}
    for path in sorted(Path(args.directory).glob(args.pattern)):
        predicted = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(predicted, dict) or not predicted:
            continue
        items = flatten(manual, predicted, collapse_partial=not args.tres_classes)
        covered = {code for code in predicted if code in manual}
        if not covered:
            continue


        items = [i for i in items if i.document in covered]
        summary = summarize(items, resamples=args.resamples, seed=args.seed)
        summaries[path.stem] = summary
        rows.append({
            "run": path.stem.replace("_predictions", ""),
            "n": summary["n_items"], "docs": summary["n_documents"],
            "accuracy": summary["accuracy"],
            "ci_low": summary["accuracy_ci_document"]["low"],
            "ci_high": summary["accuracy_ci_document"]["high"],
            "baseline": summary["majority_baseline"]["accuracy"],
            "lift": summary["lift_over_baseline"],
            "beats_baseline": summary["beats_baseline_ci"],
            "kappa": summary["cohens_kappa"],
            "problem_recall": summary["problem_detection"]["recall"],
            "problem_precision": summary["problem_detection"]["precision"],
        })
    rows.sort(key=lambda r: (r["accuracy"] is None, -(r["accuracy"] or 0)))
    header = (f"{'run':42s} {'N':>4s} {'acc':>7s} {'IC95 por plano':>17s} "
              f"{'piso':>7s} {'ganho':>7s} {'κ':>7s} {'rec.prob':>9s} {'>piso':>6s}")
    print(header)
    print("-" * len(header))
    for row in rows:
        interval = f"[{_pct(row['ci_low'])},{_pct(row['ci_high'])}]"
        kappa = f"{row['kappa']:7.3f}" if row["kappa"] is not None else "    n/a"
        print(f"{row['run']:42s} {row['n']:4d} {_pct(row['accuracy'])} {interval:>17s} "
              f"{_pct(row['baseline'])} {_pct(row['lift'])} {kappa} "
              f"{_pct(row['problem_recall'])} {'sim' if row['beats_baseline'] else 'NÃO':>6s}")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(
            {"rows": rows, "summaries": summaries, "provenance": _provenance()},
            indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\n[save] {args.out}")
    return 0


def cmd_compare(args) -> int:
    manual, _ = load_manual(args.mapping)
    predicted_a = json.loads(args.a.read_text(encoding="utf-8"))
    predicted_b = json.loads(args.b.read_text(encoding="utf-8"))
    shared = {code for code in predicted_a if code in predicted_b and code in manual}
    if not shared:
        print("ERRO: os dois runs não têm disciplinas em comum", file=sys.stderr)
        return 2
    restricted = {code: manual[code] for code in shared}
    binario = not args.tres_classes
    items_a = flatten(restricted, predicted_a, collapse_partial=binario)
    items_b = flatten(restricted, predicted_b, collapse_partial=binario)
    test = mcnemar(items_a, items_b)
    test["documents"] = sorted(shared)
    test["provenance"] = _provenance(a=str(args.a), b=str(args.b))
    print(f"A = {args.a.stem}\nB = {args.b.stem}")
    print(f"Itens pareados: {test['paired_items']} em {len(shared)} planos")
    print(f"Acurácia A: {test['accuracy_a']:.1%}   Acurácia B: {test['accuracy_b']:.1%}"
          f"   Δ = {test['delta']:+.1%}")
    print(f"Discordantes: só A acertou = {test['only_a_hit']}, "
          f"só B acertou = {test['only_b_hit']}")
    print(f"McNemar exato: p = {test['p_value']:.4f}")
    if test["p_value"] <= 0.05:
        verdict = "diferença estatisticamente detectável"
    elif test["underpowered"]:
        verdict = (f"INDECIDÍVEL: só {test['discordant']} pares discordantes; seriam "
                   f"necessários ≥{test['min_pairs_for_significance']} na mesma direção "
                   "para qualquer p < 0,05")
    else:
        verdict = "diferença compatível com ruído; não sustenta conclusão"
    print(f"Leitura (α=0,05): {verdict}")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(test, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[save] {args.out}")
    return 0


def _one_plan(code: str, entry, args) -> tuple[str, dict]:
    pdf_name = entry if isinstance(entry, str) else (entry.get("file") or entry.get("pdf"))
    subject = None if isinstance(entry, str) else entry.get("subject")


    path = Path(args.plans_dir) / pdf_name if args.plans_dir else FINAIS_DIR / pdf_name
    if not path.exists():
        return code, {"error": f"PDF ausente: {pdf_name}"}
    started = time.time()
    try:
        response = run_analyze_live(
            path, base_url=args.base_url, subject=None if args.end_to_end else subject,
            check_links=args.check_links, return_details=True, mode=args.mode,
            timeout=args.timeout, semester=args.semester, course=args.course,
            no_cache=args.repeats > 1 or args.no_cache)
    except Exception as exc:
        return code, {"error": f"{type(exc).__name__}: {exc}"}
    result = response.get("result") or {}
    sections = result.get("sections") or {}
    return code, {
        "labels": {section: data["label"] for section, data in sections.items()},


        "analysis_id": response.get("analysis_id"),
        "usage": response.get("usage") or {},
        "subject_match": response.get("subject_match"),
        "subject_predicted": response.get("subject"),
        "subject_expected": subject,
        "warnings": result.get("warnings", []),
        "duration_s": round(time.time() - started, 2),
    }


def _one_repeat(index: int, mapping: dict, args) -> dict:
    labels, details = {}, {}
    if args.workers > 1:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = [pool.submit(_one_plan, code, entry, args)
                       for code, entry in mapping.items()]
            results = [future.result() for future in futures]
    else:
        results = []
        for code, entry in mapping.items():
            results.append(_one_plan(code, entry, args))
            time.sleep(args.sleep_between)
    for code, payload in results:
        details[code] = payload
        if payload.get("labels"):
            labels[code] = payload["labels"]
        status = payload.get("error") or f"{len(payload.get('labels', {}))} vereditos"
        print(f"  [rep {index + 1}] {code:20s} {status}")
    return {"labels": labels, "details": details}


def cmd_run(args) -> int:
    manual, mapping = load_manual(args.mapping)
    mapping = {code: entry for code, entry in mapping.items() if code in manual}
    repeats = []
    for index in range(args.repeats):
        print(f"[rep {index + 1}/{args.repeats}]")
        repeats.append(_one_repeat(index, mapping, args))

    per_repeat = []
    for repeat in repeats:
        items = flatten(manual, repeat["labels"], collapse_partial=not args.tres_classes)
        per_repeat.append(summarize(items, resamples=args.resamples, seed=args.seed))
    consolidated = majority_vote([r["labels"] for r in repeats])
    consolidated_summary = summarize(flatten(manual, consolidated,
                                 collapse_partial=not args.tres_classes),
                                     resamples=args.resamples, seed=args.seed)
    stability = repeat_stability([r["labels"] for r in repeats])

    matcher = None
    if args.end_to_end:
        checked = [d for repeat in repeats for d in repeat["details"].values()
                   if d.get("subject_expected")]
        hits = sum(1 for d in checked if d.get("subject_predicted") == d["subject_expected"])
        matcher = {"checked": len(checked), "hit": hits,
                   "accuracy": hits / len(checked) if checked else None}

    usage = [d.get("usage", {}) for repeat in repeats for d in repeat["details"].values()]
    report = {
        "label": args.label,
        "config": {"repeats": args.repeats, "mode": args.mode,
                   "evaluation": "end_to_end" if args.end_to_end else "known_subject",
                   "base_url": args.base_url, "check_links": args.check_links},
        "per_repeat": per_repeat,
        "across_repeats": {
            "accuracy": aggregate(s["accuracy"] for s in per_repeat),
            "kappa": aggregate(s["cohens_kappa"] for s in per_repeat),
            "problem_recall": aggregate(s["problem_detection"]["recall"] for s in per_repeat),
            "coverage": aggregate(s["coverage"] for s in per_repeat),
        },
        "stability": stability,
        "majority_vote": consolidated_summary,
        "matcher": matcher,
        "usage_total": {
            "calls": len(usage),
            "input_tokens": sum(u.get("input_tokens") or u.get("prompt_tokens") or 0 for u in usage),
            "output_tokens": sum(u.get("output_tokens") or u.get("completion_tokens") or 0 for u in usage),
        },
        "failures": {code: d["error"] for repeat in repeats
                     for code, d in repeat["details"].items() if d.get("error")},
        "provenance": _provenance(mapping=str(args.mapping),
                                  mapping_sha256=hashlib.sha256(args.mapping.read_bytes()).hexdigest()),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    for index, repeat in enumerate(repeats):
        path = args.out.with_name(f"{args.out.stem}_rep{index + 1}_predictions.json")
        path.write_text(json.dumps(repeat["labels"], indent=2, ensure_ascii=False), encoding="utf-8")
    print()
    print(format_summary(f"{args.label} (voto majoritário de {args.repeats})",
                         consolidated_summary, binario=not args.tres_classes))
    across = report["across_repeats"]["accuracy"]
    print()
    print(f"Acurácia entre repetições: média {_pct(across['mean'])}"
          f"  dp {_pct(across['stdev'])}  faixa [{_pct(across['min'])},{_pct(across['max'])}]")
    if stability["unstable_items"]:
        print(f"Itens instáveis entre execuções idênticas: {stability['unstable_items']}"
              f"/{stability['items']} ({stability['unstable_fraction']:.1%})")
    if matcher:
        print(f"Matcher: {matcher['hit']}/{matcher['checked']} disciplinas corretas")
    print(f"[save] {args.out}")
    return 0


def cmd_pool(args) -> int:
    manual, _ = load_manual(args.mapping)
    arquivos = sorted(Path(args.directory).glob(args.pattern))
    if len(arquivos) < 2:
        print(f"ERRO: {len(arquivos)} arquivo(s) para {args.pattern}; são necessárias ao menos 2 repetições",
              file=sys.stderr)
        return 2
    binario = not args.tres_classes
    runs = [json.loads(a.read_text(encoding="utf-8")) for a in arquivos]
    por_rep = [summarize(flatten(manual, r, collapse_partial=binario),
                         resamples=args.resamples, seed=args.seed) for r in runs]
    voto = majority_vote(runs)
    consolidado = summarize(flatten(manual, voto, collapse_partial=binario),
                            resamples=args.resamples, seed=args.seed)
    estab = repeat_stability(runs)
    relatorio = {
        "label": args.label or args.pattern, "repeats": len(runs),
        "arquivos": [str(a) for a in arquivos],
        "per_repeat_accuracy": [s["accuracy"] for s in por_rep],
        "across_repeats": {
            "accuracy": aggregate(s["accuracy"] for s in por_rep),
            "kappa": aggregate(s["cohens_kappa"] for s in por_rep),
            "problem_recall": aggregate(s["problem_detection"]["recall"] for s in por_rep),
            "problem_precision": aggregate(s["problem_detection"]["precision"] for s in por_rep),
        },
        "stability": estab, "majority_vote": consolidado,
        "provenance": _provenance(),
    }
    print(format_summary(f"{relatorio['label']} (voto majoritário de {len(runs)})",
                         consolidado, binario=binario))
    a = relatorio["across_repeats"]["accuracy"]
    print(f"\nAcurácia por repetição: {[f'{x:.1%}' for x in relatorio['per_repeat_accuracy']]}")
    print(f"Entre repetições: média {_pct(a['mean'])}  dp {_pct(a['stdev'])}  "
          f"faixa [{_pct(a['min'])},{_pct(a['max'])}]")
    print(f"Itens instáveis: {estab['unstable_items']}/{estab['items']} ({estab['unstable_fraction']:.1%})")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(relatorio, indent=2, ensure_ascii=False), encoding="utf-8")
        voto_path = args.out.with_name(args.out.stem + "_voto_predictions.json")
        voto_path.write_text(json.dumps(voto, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[save] {args.out}\n[save] {voto_path}  (use em `compare`)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description='Harness de avaliação: repetições, incerteza e comparação pareada entre runs.')
    parser.add_argument("--mapping", type=Path, default=Path("scripts/benchmark_mapping.json"))
    parser.add_argument("--resamples", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--tres-classes", action="store_true",
                        help="Mantém 'parcialmente' separado; o padrão funde em nao_conforme "
                             "(veredito binário). Use para reler artefatos históricos.")
    sub = parser.add_subparsers(dest="command", required=True)

    report = sub.add_parser("report", help="Métricas completas de um arquivo de predições")
    report.add_argument("--predictions", type=Path, required=True)
    report.add_argument("--out", type=Path)
    report.set_defaults(func=cmd_report)

    sweep = sub.add_parser("sweep", help="Reprocessa todos os artefatos históricos")
    sweep.add_argument("--directory", default="out")
    sweep.add_argument("--pattern", default="*_predictions.json")
    sweep.add_argument("--out", type=Path)
    sweep.set_defaults(func=cmd_sweep)

    compare = sub.add_parser("compare", help="McNemar exato entre dois runs")
    compare.add_argument("--a", type=Path, required=True)
    compare.add_argument("--b", type=Path, required=True)
    compare.add_argument("--out", type=Path)
    compare.set_defaults(func=cmd_compare)

    pool = sub.add_parser("pool", help="Consolida N repetições já executadas")
    pool.add_argument("--directory", default="out/eval")
    pool.add_argument("--pattern", required=True, help="ex.: 'lote_atual_mini_rep*_predictions.json'")
    pool.add_argument("--label")
    pool.add_argument("--out", type=Path)
    pool.set_defaults(func=cmd_pool)

    run = sub.add_parser("run", help="Executa n repetições contra o servidor")
    run.add_argument("--label", default="run")
    run.add_argument("--repeats", type=int, default=3)
    run.add_argument("--base-url", default="http://localhost:5001")
    run.add_argument("--mode", choices=["text", "multimodal"], default="text")
    run.add_argument("--end-to-end", action="store_true",
                     help="Não fornecer subject; avalia também o matcher")
    run.add_argument("--check-links", action="store_true")
    run.add_argument("--plans-dir", help="Pasta dos planos; default data/BSI_MC_2024_2/finais")
    run.add_argument("--no-cache", action="store_true",
                     help="Ignora o cache de resposta do servidor. Já é automático "
                          "com --repeats > 1: medir variância exige chamadas reais.")
    run.add_argument("--semester", help="Escopo de vigência dos requisitos, ex.: 2024/2")
    run.add_argument("--course", help="Curso do contexto de aplicabilidade, ex.: BSI")
    run.add_argument("--workers", type=int, default=1)
    run.add_argument("--sleep-between", type=float, default=1.0)
    run.add_argument("--timeout", type=float, default=300.0)
    run.add_argument("--out", type=Path, default=Path("out/eval_run.json"))
    run.set_defaults(func=cmd_run)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
