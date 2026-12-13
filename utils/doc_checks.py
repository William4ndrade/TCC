from __future__ import annotations

import re
import unicodedata


ITALIC_FLAG = 1 << 1
BOLD_FLAG = 1 << 4


_ENTRY_START = re.compile(r"(?m)^\s*(?=[A-ZÀ-Ý][A-ZÀ-Ý'\-\. ]{2,},\s)")


_HEADINGS = ("bibliografia", "basica", "complementar", "digital", "referencias")


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _is_heading(text: str) -> bool:
    folded = _fold(text)
    return bool(folded) and all(word in _HEADINGS or word.isdigit()
                                for word in folded.split())


_NOISE = ("sei ufu", "pagina", "https www sei", "ficha de componente")


def split_entries(text: str) -> list[str]:
    flat = re.sub(r"[ \t]+", " ", text or "")
    entries = []
    for part in _ENTRY_START.split(flat):
        folded = _fold(part)
        if len(folded) > 40 and not any(noise in folded[:80] for noise in _NOISE):
            entries.append(part.strip())
    return entries


def _signature(entry: str, size: int = 8) -> list[str]:
    return [token for token in _fold(entry).split() if len(token) > 3][:size]


def entry_present(entry: str, corpus: str, *, ratio: float = 0.75) -> bool:
    signature = _signature(entry)
    if not signature:
        return False
    folded = _fold(corpus)
    hits = sum(1 for token in signature if token in folded)
    return hits >= max(4, round(ratio * len(signature)))


def compare_bibliography(ficha_text: str, plan_text: str) -> dict:
    entries = split_entries(ficha_text)
    found, missing = [], []
    for entry in entries:
        (found if entry_present(entry, plan_text) else missing).append(entry)
    return {"expected": len(entries), "found": len(found),
            "missing": missing,
            "coverage": len(found) / len(entries) if entries else None}


_FIM_BIBLIOGRAFIA = ("aprovacao", "aprovado em reuniao", "documento assinado eletronicamente",
                     "referencia processo", "a autenticidade deste documento")


def _bibliography_spans(pages: list[dict]) -> list[dict]:
    collected, started = [], False
    for page in pages:
        for span in page.get("spans", []):
            text = span.get("text", "")
            folded = _fold(text)
            if not started and "bibliografia" in folded:
                started = True
            elif started and any(folded.startswith(fim) for fim in _FIM_BIBLIOGRAFIA):
                return collected
            if started and text.strip():
                collected.append(span)
    return collected


def highlight_titles(pages: list[dict]) -> dict:
    spans = _bibliography_spans(pages)
    if not spans:
        return {"measurable": False, "reason": "sem spans de bibliografia no documento"}
    entries, current = [], None
    for span in spans:
        text = span.get("text", "")
        if _is_heading(text):
            continue
        if _ENTRY_START.match(text) or current is None:
            current = {"text": "", "estilo": None}
            entries.append(current)
        current["text"] += text


        if current["estilo"] is None and text.strip():
            flags = span.get("flags", 0)
            if flags & BOLD_FLAG:
                current["estilo"] = "negrito"
            elif flags & ITALIC_FLAG:
                current["estilo"] = "itálico"
    entries = [e for e in entries if len(_fold(e["text"])) > 40]
    if not entries:
        return {"measurable": False, "reason": "nenhuma referência isolada na seção"}
    bold = [e for e in entries if e["estilo"] == "negrito"]
    italic = [e for e in entries if e["estilo"] == "itálico"]
    highlighted = [e for e in entries if e["estilo"]]
    used = {e["estilo"] for e in highlighted}
    return {"measurable": True, "entries": len(entries),
            "with_bold": len(bold), "with_italic": len(italic),
            "with_highlight": len(highlighted),
            "ratio": len(highlighted) / len(entries),
            "styles_used": sorted(used),

            "consistent": len(used) <= 1,
            "underline_not_measurable": not highlighted,
            "without_highlight": [e["text"].strip()[:120] for e in entries
                                  if not e["estilo"]][:5]}


def compare_section_text(ficha_section: str, plan_section: str, *, min_run: int = 3) -> dict:
    from difflib import SequenceMatcher

    ficha_words = _fold(ficha_section).split()
    plan_words = _fold(plan_section).split()
    if not ficha_words:
        return {"comparable": False, "reason": "seção ausente na ficha"}
    if not plan_words:
        return {"comparable": False, "reason": "seção ausente no plano"}
    matcher = SequenceMatcher(None, ficha_words, plan_words, autojunk=False)
    missing = []
    for tag, i1, i2, _j1, _j2 in matcher.get_opcodes():
        if tag in ("delete", "replace") and i2 - i1 >= min_run:
            missing.append(" ".join(ficha_words[i1:i2]))
    return {"comparable": True, "similarity": matcher.ratio(),
            "ficha_words": len(ficha_words), "missing_runs": missing[:5],
            "missing_words": sum(len(run.split()) for run in missing)}


def section_facts(ficha_sections: dict, plan_sections: dict,
                  sections=("ementa", "objetivos", "programa")) -> dict:
    return {section: compare_section_text(ficha_sections.get(section, ""),
                                          plan_sections.get(section, ""))
            for section in sections}


def render_section_facts(facts: dict) -> list[str]:
    lines = []
    for section, result in facts.items():
        if not result.get("comparable"):
            lines.append(f"{section}: comparação ficha × plano não realizada "
                         f"({result.get('reason')}).")
            continue
        if not result["missing_runs"]:
            lines.append(f"{section}: nenhum trecho da ficha ausente no plano "
                         f"(similaridade {result['similarity']:.0%}).")
            continue
        lines.append(f"{section}: {result['missing_words']} de "
                     f"{result['ficha_words']} palavras da ficha não localizadas no plano "
                     f"(similaridade {result['similarity']:.0%}). Trechos:")
        for run in result["missing_runs"]:
            lines.append(f"  ficha diz e o plano não repete: \"{run[:150]}\"")
    return lines


_NORMA = re.compile(
    r"(resolu[çc][ãa]o|decis[ãa]o\s+administrativa)\s+(?:([A-Z]{3,})\s+)?"
    r"(?:n[º°o.]*\s*)?(\d{1,4})\s*/\s*(\d{4})(?:\s*/\s*([A-Z]{3,}))?",
    re.IGNORECASE)


def normative_refs(text: str) -> list[dict]:
    refs, seen = [], set()
    for match in _NORMA.finditer(re.sub(r"\s+", " ", text)):
        kind, orgao_antes, numero, ano, orgao_depois = match.groups()
        orgao = (orgao_antes or orgao_depois or "").upper() or None
        key = (_fold(kind), orgao, int(numero), ano)
        if key in seen:
            continue
        seen.add(key)
        refs.append({"key": key, "text": match.group(0)})
    return refs


def _same_norm(a: tuple, b: tuple) -> bool:


    return a[0] == b[0] and a[2:] == b[2:] and (a[1] is None or b[1] is None or a[1] == b[1])


_FICHA_CAMPOS = {
    "codigo": r"c[óo]digo\s*:\s*([A-Z]{2,}\d{3,})",
    "nome": r"componente\s+curricular\s*:\s*([^\n]+)",
    "ch_teorica": r"ch\s+total\s+te[óo]rica\s*:\s*(\d+)",
    "ch_pratica": r"ch\s+total\s+pr[áa]tica\s*:\s*(\d+)",
    "ch_total": r"ch\s+total\s*:\s*(\d+)",
}
_PLANO_CAMPOS = {
    "codigo": r"c[óo]digo\s*:\s*([A-Z]{2,}\d{3,})",
    "ch_teorica": r"te[óo]rica\s*:\s*(\d+)",
    "ch_pratica": r"pr[áa]tica\s*:\s*(\d+)",
    "ch_total": r"total\s*:\s*(\d+)",
}


def _campo(padroes: dict, nome: str, texto: str):
    match = re.search(padroes[nome], texto, re.IGNORECASE)
    return match.group(1).strip() if match else None


def _campos_tabela(ficha_text: str) -> dict:
    campos = {}
    linhas = [l for l in (ficha_text or "").splitlines()]
    for i, linha in enumerate(linhas):
        rotulos = _fold(linha)
        if "ch total teorica" in rotulos and "ch total pratica" in rotulos:
            abaixo = next((l for l in linhas[i + 1:i + 4] if re.search(r"\d", l)), "")
            numeros = re.findall(r"\d+", abaixo)
            if len(numeros) >= 3:
                campos.update(ch_teorica=numeros[0], ch_pratica=numeros[1], ch_total=numeros[2])
        if re.search(r"c[óo]digo\s*:", linha, re.I) and re.search(r"componente\s+curricular\s*:", linha, re.I):
            abaixo = next((l for l in linhas[i + 1:i + 4] if l.strip()), "")
            m = re.match(r"\s*([A-Z]{2,}\s?\d{3,})\s{2,}(.+)", abaixo)
            if m:
                campos.update(codigo=m.group(1).replace(" ", ""), nome=m.group(2).strip())
    return campos


def identification_facts(ficha_text: str, plan_ident: str,
                         orientacoes: list[dict]) -> dict:
    if not plan_ident.strip():
        return {"measurable": False, "reason": "seção de identificação não localizada no plano"}
    ficha = {nome: _campo(_FICHA_CAMPOS, nome, ficha_text) for nome in _FICHA_CAMPOS}
    ficha.update(_campos_tabela(ficha_text))
    if ficha["nome"]:


        ficha["nome"] = re.sub(r"^\s*[A-Z]{2,}\s?[A-Z0-9]{3,}\s{2,}", "", ficha["nome"]).strip() or ficha["nome"]
    plano = {nome: _campo(_PLANO_CAMPOS, nome, plan_ident) for nome in _PLANO_CAMPOS}
    campos = {}
    for nome in ("codigo", "ch_teorica", "ch_pratica", "ch_total"):
        esperado, declarado = ficha[nome], plano[nome]
        if esperado is None or declarado is None:
            campos[nome] = {"comparable": False, "ficha": esperado, "plano": declarado}
            continue
        igual = (int(esperado) == int(declarado)) if esperado.isdigit() else \
            esperado.upper() == declarado.upper()
        campos[nome] = {"comparable": True, "ficha": esperado, "plano": declarado, "equal": igual}
    if ficha["nome"]:
        from difflib import SequenceMatcher


        folded = _fold(plan_ident)
        trecho = re.search(r"componente\s+(.*?)\s*unidade\b", folded)
        nome_plano = re.sub(r"\bcurricular\b", " ", trecho.group(1)).split() if trecho else []
        nome_plano = " ".join(nome_plano)
        campos["nome"] = {"comparable": True, "ficha": ficha["nome"], "plano": nome_plano or None,
                          "equal": _fold(ficha["nome"]) in folded,
                          "similarity": SequenceMatcher(None, _fold(ficha["nome"]),
                                                        nome_plano).ratio() if nome_plano else None}
    else:
        campos["nome"] = {"comparable": False, "ficha": None}

    citadas_orient = [(o["title"], ref) for o in orientacoes
                      for ref in normative_refs(o.get("text") or "")]
    normas = []
    for ref in normative_refs(plan_ident):
        fontes = sorted({titulo for titulo, outra in citadas_orient
                         if _same_norm(ref["key"], outra["key"])})
        normas.append({"text": ref["text"], "cited_by": fontes})
    return {"measurable": True, "fields": campos, "norms": normas,
            "orientacoes": len(orientacoes)}


_ROTULOS = {"codigo": "código", "nome": "nome do componente", "ch_teorica": "CH teórica",
            "ch_pratica": "CH prática", "ch_total": "CH total"}


def render_identification_facts(facts: dict) -> list[str]:
    if not facts.get("measurable"):
        return [f"identificação: comparação não realizada ({facts.get('reason')})."]
    lines = []
    for nome, campo in facts["fields"].items():
        rotulo = _ROTULOS[nome]
        if not campo["comparable"]:
            lines.append(f"identificação, {rotulo}: não extraído de "
                         f"{'ficha' if campo.get('ficha') is None else 'plano'}; sem comparação.")
        elif nome == "nome" and campo["equal"]:
            lines.append(f"identificação, {rotulo}: o nome da ficha \"{campo['ficha']}\" "
                         f"está contido literalmente na identificação do plano (texto "
                         f"adicional, como subtítulo, não altera esta medição).")
        elif nome == "nome":
            similar = (f" (similaridade {campo['similarity']:.0%})"
                       if campo.get("similarity") is not None else "")
            lines.append(f"identificação, {rotulo}: o nome da ficha \"{campo['ficha']}\" não "
                         f"aparece literalmente no plano, que traz \"{campo.get('plano') or '?'}\""
                         f"{similar}.")
        else:
            lines.append(f"identificação, {rotulo}: ficha {campo['ficha']}, plano "
                         f"{campo['plano']} — {'iguais' if campo['equal'] else 'DIFERENTES'}.")
    if not facts["norms"]:
        lines.append("identificação: nenhuma resolução ou decisão citada na seção.")
    for norma in facts["norms"]:
        if norma["cited_by"]:
            lines.append(f"identificação cita \"{norma['text']}\", também citada em: "
                         f"{'; '.join(norma['cited_by'])}.")
        else:
            lines.append(f"identificação cita \"{norma['text']}\", que NÃO é citada em "
                         f"nenhuma das {facts['orientacoes']} orientações cadastradas "
                         f"para o curso.")
    return lines


def bibliography_facts(ficha_text: str, plan_text: str, pages: list[dict]) -> dict:
    return {"coverage": compare_bibliography(ficha_text, plan_text),
            "highlight": highlight_titles(pages)}


def render_facts(facts: dict) -> list[str]:
    lines = []
    coverage = facts["coverage"]
    if coverage["expected"]:
        lines.append(
            f"Referências da bibliografia da ficha localizadas no plano: "
            f"{coverage['found']}/{coverage['expected']} (comparação textual "
            f"tolerante a quebras de linha)."
        )
        for entry in coverage["missing"][:5]:
            lines.append(f"Não localizada no plano: {entry[:160]}")
    else:


        lines.append(
            "Cobertura das referências NÃO medida: a seção de bibliografia da "
            "ficha não pôde ser isolada (ficha sem seções numeradas). Ausência "
            "de medição não é evidência de ausência de referências."
        )
    highlight = facts["highlight"]
    if highlight.get("measurable"):
        estilos = ", ".join(highlight["styles_used"]) or "nenhum"
        lines.append(
            f"Destaque tipográfico medido nos spans do PDF (não inferido do texto): "
            f"{highlight['with_highlight']}/{highlight['entries']} referências têm "
            f"negrito ou itálico (negrito: {highlight['with_bold']}, itálico: "
            f"{highlight['with_italic']}); estilos presentes: {estilos}; "
            f"uso de um único estilo em toda a lista: "
            f"{'sim' if highlight['consistent'] else 'não'}. "
            f"Cabeçalhos da seção foram desconsiderados."
        )
        if highlight.get("underline_not_measurable"):
            lines.append("Sublinhado não é medível por spans do PDF; a ausência de "
                         "negrito e itálico não exclui destaque por sublinhado.")
        for entry in highlight.get("without_highlight", []):
            lines.append(f"Referência sem negrito nem itálico: {entry}")
    else:
        lines.append(f"Destaque tipográfico não pôde ser medido: {highlight.get('reason')}.")
    return lines
