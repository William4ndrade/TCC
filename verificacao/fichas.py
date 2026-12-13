from __future__ import annotations

import re
from difflib import get_close_matches

from utils.analyzer import _collect_sections
from utils.doc_checks import _fold

_TITULOS = {"ementa": "ementa", "objetivos": "objetivos", "objetivo": "objetivos",
            "programa": "programa", "descricao do programa": "programa",
            "conteudo programatico": "programa", "justificativa": "justificativa",
            "bibliografia basica": "bibliografia", "bibliografia complementar": "bibliografia",
            "bibliografia complemntar": "bibliografia", "bibliografia": "bibliografia"}
_OUTRO_TITULO = re.compile(r"^[A-ZÇÃÕÁÉÍÓÚÂÊÔ][A-ZÇÃÕÁÉÍÓÚÂÊÔ \-]{3,}$")


def secoes_ficha(texto: str) -> dict:
    secoes = _collect_sections(texto, "ficha") if texto else {}
    if any(secoes.get(s) for s in ("ementa", "programa", "objetivos")):
        return secoes
    saida: dict[str, str] = {}
    atual = None
    for linha in (texto or "").splitlines():
        limpa = linha.strip()
        chave = _fold(limpa)
        parece_titulo = (4 <= len(limpa) <= 40 and limpa == limpa.upper()
                         and re.search(r"[A-ZÇÃÕÁÉÍÓÚ]{3}", limpa) is not None)
        if parece_titulo and chave not in _TITULOS:

            proximo = get_close_matches(chave, _TITULOS, n=1, cutoff=0.8)
            chave = proximo[0] if proximo else chave
        if chave in _TITULOS:
            atual = _TITULOS[chave]
            saida[atual] = saida.get(atual, "") + ("\n" if saida.get(atual) else "")
            continue
        if _OUTRO_TITULO.match(limpa):
            atual = None
            continue
        if atual:
            saida[atual] += limpa + "\n"
    return {**secoes, **{k: v for k, v in saida.items() if v.strip()}}


def trigramas(texto: str) -> set[tuple[str, str, str]]:
    palavras = _fold(texto).split()
    return set(zip(palavras, palavras[1:], palavras[2:]))


def boilerplate(textos: list[str], *, min_docs: int = 10, fracao_palavras: float = 0.3) -> dict:
    from collections import Counter
    tri, pal = Counter(), Counter()
    for texto in textos:
        tri.update(trigramas(texto))
        pal.update(set(_fold(texto).split()))
    corte = max(min_docs, int(fracao_palavras * len(textos)))
    return {"trigramas": {t for t, n in tri.items() if n >= min_docs},
            "palavras": {w for w, n in pal.items() if n >= corte and not w.isdigit()}}
