import argparse
import json
import os
import sys
from pathlib import Path

import requests


def corpo(item: dict, comum: dict, alias: dict) -> dict:
    return {**comum, "title": f"Checklist BSI-MC 2024/2 — {item['criterio']}", "quote": item["quote"],
            "sections": item["sections"], "source_id": alias["checklist"]}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("arquivo", type=Path)
    parser.add_argument("--base-url", default="http://127.0.0.1:5002")
    parser.add_argument("--alias", action="append", default=[], metavar="NOME=ID")
    args = parser.parse_args()
    dados = json.loads(args.arquivo.read_text(encoding="utf-8"))
    alias = dict(dados["fontes_alias"])
    for par in args.alias:
        nome, _, valor = par.partition("=")
        if not nome or not valor:
            parser.error(f"--alias espera NOME=ID, recebeu '{par}'")
        alias[nome] = valor
    cabecalho = {"X-Admin-Token": os.environ["ADMIN_TOKEN"]} if os.environ.get("ADMIN_TOKEN") else {}
    falhas = 0
    for item in dados["requisitos"]:
        r = requests.post(f"{args.base_url}/api/requirements", json=corpo(item, dados["comum"], alias),
                          headers=cabecalho, timeout=30)
        if r.status_code == 201:
            print(f"[ok]    {item['codigo']}")
        else:
            falhas += 1
            print(f"[falha] {item['codigo']}: {r.json().get('error')}")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
