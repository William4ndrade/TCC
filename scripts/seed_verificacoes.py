import argparse
import json
import sys
from pathlib import Path

import requests


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("catalogo", type=Path)
    parser.add_argument("--base-url", default="http://127.0.0.1:5002")
    parser.add_argument("--alias", action="append", default=[], metavar="NOME=ID",
                        help="troca o ID de uma fonte do catálogo (ex.: checklist=ab12cd34ef56); "
                             "os IDs das orientações são gerados no cadastro e mudam a cada banco")
    args = parser.parse_args()
    dados = json.loads(args.catalogo.read_text(encoding="utf-8"))
    alias, comum = dados.get("fontes_alias", {}), dados.get("comum", {})
    for par in args.alias:
        nome, _, valor = par.partition("=")
        if not nome or not valor:
            parser.error(f"--alias espera NOME=ID, recebeu '{par}'")
        alias[nome] = valor
    falhas = 0
    for item in dados["verificacoes"]:
        corpo = {**comum, **item, "fontes": []}
        for fonte in item["fontes"]:
            fonte = dict(fonte)
            for chave in ("source_id", "requisito_id"):
                if chave in fonte:
                    fonte[chave] = alias.get(fonte[chave], fonte[chave])
            corpo["fontes"].append(fonte)
        resposta = requests.post(f"{args.base_url}/api/verificacoes", json=corpo, timeout=30)
        if resposta.status_code == 201:
            print(f"[ok]    {item['codigo']}")
        else:
            falhas += 1
            print(f"[falha] {item['codigo']}: {resposta.json().get('error')}")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
