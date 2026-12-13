from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import requests

from scripts.benchmark import FINAIS_DIR
from scripts.eval_harness import load_manual


def preparar(base_url, pdf, *, subject=None, semester=None, course=None, timeout=300,
             schema_enums=None, identification_facts=None):
    data = {"mode": "text", "prepare_only": "1", "no_cache": "1"}
    for chave, valor in (("subject", subject), ("semester", semester), ("course", course)):
        if valor:
            data[chave] = valor
    for chave, valor in (("schema_enums", schema_enums),
                         ("identification_facts", identification_facts)):
        if valor is not None:
            data[chave] = "1" if valor else "0"
    with open(pdf, "rb") as fh:
        resposta = requests.post(f"{base_url}/api/analyze",
                                 files={"file": (pdf.name, fh, "application/pdf")},
                                 data=data, timeout=timeout)
    resposta.raise_for_status()
    return resposta.json()


def linha_jsonl(preparo, *, max_tokens=8192, model=None):
    corpo = {
        "model": model or preparo["model"],
        "messages": [{"role": "system", "content": preparo["system_prompt"]},
                     {"role": "user", "content": preparo["prompt"]}],
        "response_format": {"type": "json_schema", "json_schema": {
            "name": "teaching_plan_analysis", "strict": True, "schema": preparo["schema"]}},
        "max_completion_tokens": max_tokens,
    }
    return {"custom_id": preparo["analysis_id"], "method": "POST",
            "url": "/v1/chat/completions", "body": corpo}


def cmd_submit(args):
    manual, mapping = load_manual(args.mapping)
    mapping = {c: e for c, e in mapping.items() if c in manual}
    from openai import OpenAI
    cliente = OpenAI(api_key=json.loads(Path("config.json").read_text())
                     ["providers"]["items"]["openai"]["api_key"])

    pedidos, indice = [], {}
    for repeticao in range(args.repeats):
        for code, entrada in mapping.items():
            pdf = Path(args.plans_dir or FINAIS_DIR) / entrada["file"]
            if not pdf.exists():
                print(f"[skip] {code}: {pdf.name} não existe")
                continue
            preparo = preparar(args.base_url, pdf,
                               subject=None if args.end_to_end else entrada.get("subject"),
                               semester=args.semester, course=args.course,
                               schema_enums=None if args.schema_enums is None
                               else args.schema_enums == "on",
                               identification_facts=None if args.ident_facts is None
                               else args.ident_facts == "on")
            pedidos.append(linha_jsonl(preparo, model=args.model))
            indice[preparo["analysis_id"]] = {"code": code, "repeticao": repeticao + 1,
                                              "subject": preparo["subject"]}
            print(f"  [rep {repeticao+1}] {code:20s} preparado ({preparo['analysis_id'][:8]})")

    if not pedidos:
        print("Nada a submeter", file=sys.stderr)
        return 2
    jsonl = Path(args.out).with_suffix(".jsonl")
    jsonl.write_text("\n".join(json.dumps(p, ensure_ascii=False) for p in pedidos), encoding="utf-8")
    arquivo = cliente.files.create(file=jsonl.open("rb"), purpose="batch")
    lote = cliente.batches.create(input_file_id=arquivo.id,
                                  endpoint="/v1/chat/completions",
                                  completion_window="24h",
                                  metadata={"label": args.label})
    estado = {"batch_id": lote.id, "label": args.label, "indice": indice,
              "model": args.model,
              "jsonl": str(jsonl), "base_url": args.base_url, "submetido_em": time.time()}
    Path(args.out).write_text(json.dumps(estado, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nlote {lote.id} submetido com {len(pedidos)} requisições")
    print(f"estado em {args.out} — colete com: batch_runner.py collect --state {args.out}")
    return 0


def cmd_collect(args):
    estado = json.loads(Path(args.state).read_text(encoding="utf-8"))
    from openai import OpenAI
    cliente = OpenAI(api_key=json.loads(Path("config.json").read_text())
                     ["providers"]["items"]["openai"]["api_key"])
    lote = cliente.batches.retrieve(estado["batch_id"])
    print(f"lote {lote.id}: {lote.status}  ({lote.request_counts})")
    if lote.status != "completed":
        print("ainda não concluído; rode de novo mais tarde")
        return 1
    saida = cliente.files.content(lote.output_file_id).text
    predicoes, falhas = {}, {}
    for linha in saida.splitlines():
        if not linha.strip():
            continue
        item = json.loads(linha)
        meta = estado["indice"].get(item["custom_id"], {})
        corpo = (item.get("response") or {}).get("body") or {}
        escolha = (corpo.get("choices") or [{}])[0]
        texto = (escolha.get("message") or {}).get("content")
        if not texto:
            falhas[meta.get("code", item["custom_id"])] = item.get("error") or "resposta vazia"
            continue

        r = requests.post(f"{estado['base_url']}/api/analyses/{item['custom_id']}/complete",
                          json={"response": texto, "usage": corpo.get("usage") or {},
                                "finish_reason": escolha.get("finish_reason", "stop"),


                                "model": corpo.get("model"),
                                "executed_via": "batch"}, timeout=120)
        if r.status_code != 200:
            falhas[meta.get("code", item["custom_id"])] = r.text[:200]
            continue
        rep = meta.get("repeticao", 1)
        predicoes.setdefault(rep, {})[meta["code"]] = {
            s: v["label"] for s, v in r.json()["result"]["sections"].items()}

    base = Path(args.state).with_suffix("")
    for rep, pred in sorted(predicoes.items()):
        destino = Path(f"{base}_rep{rep}_predictions.json")
        destino.write_text(json.dumps(pred, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[save] {destino}  ({len(pred)} planos)")
    if falhas:
        print(f"\nfalhas: {json.dumps(falhas, ensure_ascii=False)[:600]}")
    print("\nAvalie com: eval_harness.py report --predictions <arquivo>")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description='Executa um conjunto de análises pela Batch API — 50% mais barato.')
    ap.add_argument("--mapping", type=Path, default=Path("scripts/benchmark_mapping.json"))
    sub = ap.add_subparsers(dest="comando", required=True)

    s = sub.add_parser("submit", help="Prepara e submete o lote")
    s.add_argument("--label", default="lote")
    s.add_argument("--repeats", type=int, default=1)
    s.add_argument("--base-url", default="http://127.0.0.1:5002")
    s.add_argument("--plans-dir")
    s.add_argument("--semester")
    s.add_argument("--course")
    s.add_argument("--end-to-end", action="store_true")
    s.add_argument("--schema-enums", choices=["on", "off"],
                   help="Ablação: liga/desliga os enums derivados do catálogo no schema")
    s.add_argument("--ident-facts", choices=["on", "off"],
                   help="Ablação: liga/desliga a medição de identificação no prompt")
    s.add_argument("--model", help="Troca o modelo do lote. O preparo é independente do\n"
                   "modelo; o /complete registra o modelo que de fato respondeu.")
    s.add_argument("--out", default="out/eval/lote.json")
    s.set_defaults(func=cmd_submit)

    c = sub.add_parser("collect", help="Coleta o lote e consolida pelo backend")
    c.add_argument("--state", required=True)
    c.set_defaults(func=cmd_collect)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
