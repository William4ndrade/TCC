from __future__ import annotations

from utils.doc_checks import _fold
from utils.requirements import applicable_requirements
from verificacao.medidas import VERIFICADORES, Contexto, achado


SECAO_DO_CRITERIO = {
    "Identificação": "identificacao", "Ementa": "ementa", "Justificativa": "justificativa",
    "Objetivos": "objetivos", "Programa": "programa",
    "Metodologia (organização das aulas)": "metodologia", "Metodologia (Cronograma)": "metodologia",
    "Metodologia (TDIC)": "metodologia", "Metodologia (Atendimento)": "metodologia",
    "Avaliação (atividades avaliativas)": "avaliacao",
    "Avaliação (recuperação de aprendizagem)": "avaliacao",
    "Bibliografia": "bibliografia", "Modelo do Plano": None,
}


def chave_docente(nome: str | None) -> str | None:
    return _fold(nome) if nome else None


ROTULOS = {"ok": "OK", "nao_ok": "Não OK"}


def veredito(achados: list[dict]) -> str:
    status = {("observado" if a["status"] == "problema" and a.get("gravidade") == "observacao"
               else a["status"]) for a in achados}
    if "problema" in status:
        return "nao_ok"
    if "conforme" in status or "observado" in status:
        return "ok"
    return "nao_ok"


def executar(catalogo: list[dict], ctx: Contexto, *, curso=None) -> dict:
    aplicaveis, pendentes = applicable_requirements(
        catalogo, {"course": curso, "semester": ctx.semestre, "campus": None, "curriculum": None})
    resultados = []
    for verificacao in aplicaveis:
        funcao = VERIFICADORES.get(verificacao.get("verificador"))
        try:
            if funcao is None:
                raise LookupError(f"verificador '{verificacao.get('verificador')}' inexistente no código")
            saida = funcao(ctx, verificacao.get("parametros") or {})
        except Exception as exc:
            saida = [achado("nao_medivel", f"Falha ao executar a verificação: {type(exc).__name__}: {exc}")]
        for item in saida:
            resultados.append({"verificacao": verificacao["codigo"], "verificacao_id": verificacao["id"],
                               "titulo": verificacao["titulo"], "criterio": verificacao["criterio"],
                               "gravidade": verificacao.get("gravidade", "problema"),
                               "fontes": verificacao["fontes"], "catalogo_revisado": verificacao["reviewed"],
                               **item})
    por_criterio: dict[str, list] = {}
    for item in resultados:
        por_criterio.setdefault(item["criterio"], []).append(item)
    criterios = {c: veredito(itens) for c, itens in por_criterio.items()}
    secoes: dict[str, list] = {}
    for criterio, itens in por_criterio.items():
        secao = SECAO_DO_CRITERIO.get(criterio)
        if secao:
            secoes.setdefault(secao, []).extend(itens)
    medidos = lambda itens: any(i["status"] in ("conforme", "problema") for i in itens)
    sem_medida = [c for c, itens in por_criterio.items() if not medidos(itens)]
    secoes_sem_medida = [s for s, itens in secoes.items() if not medidos(itens)]
    problemas = [r for r in resultados if r["status"] == "problema" and r["gravidade"] != "observacao"]
    return {


        "veredito": "nao_ok" if (problemas or sem_medida or not criterios) else "ok",
        "nada_medido": not any(medidos(itens) for itens in por_criterio.values()),
        "criterios_sem_medida": sem_medida,
        "secoes_sem_medida": secoes_sem_medida,
        "achados": resultados,
        "problemas": problemas,
        "observacoes": [r for r in resultados if r["status"] == "problema" and r["gravidade"] == "observacao"],
        "criterios": criterios,
        "secoes": {s: veredito(itens) for s, itens in secoes.items()},
        "verificacoes_nao_aplicadas": [v["codigo"] for v in pendentes],
        "catalogo_revisado": all(v["reviewed"] for v in aplicaveis),
    }


def render_markdown(relatorio: dict, *, titulo: str) -> str:
    linhas = [f"# {titulo}", ""]
    problemas = relatorio["problemas"]
    sem_medida = relatorio.get("criterios_sem_medida") or []
    if "veredito" in relatorio:
        rotulo = ROTULOS[relatorio["veredito"]]
        if relatorio.get("nada_medido"):
            rotulo += " (nada medido)"
        elif relatorio["veredito"] == "nao_ok" and not problemas:
            rotulo += f" ({len(sem_medida)} critério(s) sem medida)"
        linhas.append(f"**Veredito do plano: {rotulo}**")
    linhas.append(f"**{len(problemas)} problema(s)**; "
                  f"{sum(1 for v in relatorio['criterios'].values() if v == 'nao_ok')} "
                  f"de {len(relatorio['criterios'])} critérios Não OK"
                  + (f", dos quais {len(sem_medida)} sem nenhuma medida" if sem_medida else "") + ".")
    if not relatorio.get("catalogo_revisado"):
        linhas.append("> Catálogo de verificações ainda não revisado por humano.")
    linhas.append("")
    linhas.append("| Critério | Resultado |")
    linhas.append("|---|---|")
    for criterio, valor in relatorio["criterios"].items():
        linhas.append(f"| {criterio} | {ROTULOS[valor]} |")
    linhas.append("")
    for item in problemas:
        linhas.append(f"### {item['criterio']} — {item['titulo']}")
        linhas.append(item["mensagem"])
        for ev in item["evidencias"][:3]:
            pagina = f"p. {ev['pagina']}" if ev.get("pagina") else "página não localizada"
            linhas.append(f"- Plano ({pagina}): \"{ev['trecho'][:220]}\"")
        for fonte in item["fontes"][:1]:
            linhas.append(f"- Norma ({fonte['titulo']}): \"{fonte['quote'][:220]}\"")
        linhas.append("")
    if relatorio.get("observacoes"):
        linhas.append("## Observações (exigência literal da norma; gravidade definida no catálogo)")
        for item in relatorio["observacoes"]:
            linhas.append(f"- {item['criterio']} — {item['mensagem']}")
        linhas.append("")
    linhas.append("## Verificado sem problema")
    for item in relatorio["achados"]:
        if item["status"] == "conforme":
            linhas.append(f"- {item['criterio']} — {item['mensagem']}")
    medir = [i for i in relatorio["achados"] if i["status"] == "nao_medivel"]
    if medir:
        linhas.append("")
        linhas.append("## Não medido (conferir manualmente)")
        for item in medir:
            linhas.append(f"- {item['criterio']} — {item['mensagem']}")
    return "\n".join(linhas)
