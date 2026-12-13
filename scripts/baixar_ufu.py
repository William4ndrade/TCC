from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

import requests

BASE = "https://facom.ufu.br"
PAGINAS = {
    "fichas": "/graduacao/bsi-montecarmelo/fichas-de-disciplinas",
    "planos": "/graduacao/sistemas-de-informacao-campus-monte-carmelo/planos-de-ensino",
}
_LINK = re.compile(r'<a[^>]+href="([^"]*/system/files/[^"]+\.pdf)"[^>]*>(.*?)</a>', re.I | re.S)


def _slug(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", texto.lower()).strip("-")[:90]


def links(caminho: str, sessao: requests.Session) -> list[tuple[str, str]]:
    resposta = sessao.get(BASE + caminho, timeout=30)
    resposta.raise_for_status()
    vistos, saida = set(), []
    for href, texto in _LINK.findall(resposta.text):
        url = href if href.startswith("http") else BASE + href
        rotulo = html.unescape(re.sub(r"<[^>]+>", "", texto)).strip()
        if url not in vistos and rotulo:
            vistos.add(url)
            saida.append((url, rotulo))
    return saida


def nome_ficha(rotulo: str) -> str:
    m = re.match(r"\s*([A-Za-z]+)\s*(\d{3,})\s*-\s*(.+)", rotulo)
    return f"{m.group(1).lower()}{m.group(2)}-{_slug(m.group(3))}.pdf" if m else _slug(rotulo) + ".pdf"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--destino", type=Path, required=True)
    parser.add_argument("--pausa", type=float, default=0.4, help="segundos entre downloads")
    args = parser.parse_args()
    sessao = requests.Session()
    sessao.headers["User-Agent"] = "TCC-BSI-MC/2.0 (pesquisa academica)"
    indice = {}
    for tipo, caminho in PAGINAS.items():
        pasta = args.destino / tipo
        pasta.mkdir(parents=True, exist_ok=True)
        itens = links(caminho, sessao)
        print(f"{tipo}: {len(itens)} links em {caminho}")
        for url, rotulo in itens:
            nome = nome_ficha(rotulo) if tipo == "fichas" else _slug(rotulo) + ".pdf"
            alvo = pasta / nome
            if alvo.exists() and alvo.stat().st_size > 0:
                indice.setdefault(tipo, []).append({"rotulo": rotulo, "url": url, "arquivo": nome})
                continue
            r = sessao.get(url, timeout=60)
            if r.status_code != 200 or not r.content.startswith(b"%PDF"):
                print(f"  [falha {r.status_code}] {rotulo}")
                continue
            alvo.write_bytes(r.content)
            indice.setdefault(tipo, []).append({"rotulo": rotulo, "url": url, "arquivo": nome})
            time.sleep(args.pausa)
        print(f"  {len(indice.get(tipo, []))} arquivos em {pasta}")
    (args.destino / "indice.json").write_text(json.dumps(indice, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
