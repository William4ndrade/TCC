from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from utils.doc_checks import (_fold, compare_bibliography, compare_section_text,
                              highlight_titles, identification_facts, normative_refs)
from verificacao.calendario import Calendario, DIAS, parse_data
from verificacao.extracao import _compacto

VERIFICADORES: dict = {}


def verificador(nome):
    def registrar(fn):
        VERIFICADORES[nome] = fn
        return fn
    return registrar


@dataclass
class Contexto:
    plan_text: str
    sections: dict
    pages: list
    fatos: dict
    semestre: str | None = None
    ficha_text: str = ""
    ficha_sections: dict = field(default_factory=dict)
    orientacoes: list = field(default_factory=list)
    planos_do_docente: list = field(default_factory=list)
    boilerplate: dict = field(default_factory=dict)
    plano_sha256: str = ""
    check_urls: object = None

    def pagina(self, trecho: str | None) -> int | None:
        alvo = _compacto(trecho or "")[:60]
        if len(alvo) < 4:
            return None
        for page in self.pages:
            if alvo in _compacto(page.get("text", "")):
                return page["number"]
        return None

    def evidencia(self, trecho: str | None) -> dict:
        return {"trecho": (trecho or "").strip()[:400], "pagina": self.pagina(trecho)}


def achado(status, mensagem, *, evidencias=(), secao=None, criterio=None, **detalhes) -> dict:
    item = {"status": status, "mensagem": mensagem, "secao": secao,
            "evidencias": [e for e in evidencias if e and e.get("trecho")], "detalhes": detalhes}
    if criterio:
        item["criterio"] = criterio
    return item


CRITERIO_DA_SECAO = {"identificacao": "Identificação", "ementa": "Ementa", "justificativa": "Justificativa",
                     "objetivos": "Objetivos", "programa": "Programa",
                     "metodologia": "Metodologia (organização das aulas)",
                     "avaliacao": "Avaliação (atividades avaliativas)", "bibliografia": "Bibliografia"}


def _valido(valor) -> bool:
    return valor not in (None, "", "nao_verificado")


def _minutos(hhmm: str | None) -> int | None:
    if not _valido(hhmm):
        return None
    m = re.fullmatch(r"(\d{2}):(\d{2})", hhmm)
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def _duracao(item) -> int | None:
    inicio, fim = _minutos(item.get("inicio")), _minutos(item.get("fim"))
    return fim - inicio if inicio is not None and fim is not None and fim > inicio else None


@verificador("normas_citadas")
def normas_citadas(ctx: Contexto, parametros: dict) -> list[dict]:
    citadas_orient = [(o["title"], r) for o in ctx.orientacoes for r in normative_refs(o.get("text") or "")]
    from utils.doc_checks import _same_norm
    achados = []
    for secao, texto in ctx.sections.items():
        for ref in normative_refs(texto):
            fontes = sorted({t for t, outra in citadas_orient if _same_norm(ref["key"], outra["key"])})
            mesmo_numero = sorted({outra["text"] for _, outra in citadas_orient
                                   if outra["key"][0] == ref["key"][0] and outra["key"][2:] == ref["key"][2:]})
            if not fontes and mesmo_numero:
                achados.append(achado(
                    "problema", f"Cita \"{ref['text']}\", mas as orientações vigentes citam "
                    f"\"{mesmo_numero[0]}\": o órgão emissor está trocado.", secao=secao,
                    criterio=CRITERIO_DA_SECAO.get(secao), evidencias=[ctx.evidencia(ref["text"])]))
            elif not fontes:
                achados.append(achado(
                    "problema", f"Cita \"{ref['text']}\", que não consta de nenhuma das "
                    f"{len(ctx.orientacoes)} orientações vigentes cadastradas para o curso; "
                    f"conferir se está desatualizada.", secao=secao,
                    criterio=CRITERIO_DA_SECAO.get(secao), evidencias=[ctx.evidencia(ref["text"])]))
    return achados or [achado("conforme", "Todas as normas citadas constam das orientações vigentes.")]


@verificador("campos_identificacao")
def campos_identificacao(ctx: Contexto, parametros: dict) -> list[dict]:
    fatos = identification_facts(ctx.ficha_text, ctx.sections.get("identificacao", ""), [])
    if not fatos.get("measurable"):
        return [achado("nao_medivel", "Seção de identificação não localizada.")]
    if not ctx.ficha_text:
        return [achado("nao_medivel", "Sem ficha cadastrada para comparar a identificação.")]
    achados = []
    rotulos = {"codigo": "código", "ch_teorica": "CH teórica", "ch_pratica": "CH prática",
               "ch_total": "CH total", "nome": "nome do componente"}
    campos = fatos["fields"]
    if not ch_ficha_confiavel(campos):


        t, p, tot = (campos.get(k, {}).get("ficha") for k in ("ch_teorica", "ch_pratica", "ch_total"))
        achados.append(achado("nao_medivel", f"CH da ficha não lida de forma consistente "
                              f"(teórica {t}, prática {p}, total {tot}); CH não comparada."))
        campos = {k: v for k, v in campos.items() if not k.startswith("ch_")}
    for nome, campo in campos.items():
        if campo.get("comparable") and not campo.get("equal"):
            valor_plano = campo.get("plano")
            achados.append(achado(
                "problema", f"{rotulos[nome]}: ficha \"{campo['ficha']}\", plano "
                f"\"{valor_plano or 'não localizado literalmente'}\".", secao="identificacao",
                evidencias=[ctx.evidencia(str(valor_plano))] if valor_plano else []))
    if not any(a["status"] == "problema" for a in achados):
        achados.append(achado("conforme", "Os campos medidos conferem com a ficha."))
    return achados


@verificador("texto_ficha")
def texto_ficha(ctx: Contexto, parametros: dict) -> list[dict]:
    achados = []
    if not ctx.ficha_text:
        return [achado("nao_medivel", "Sem ficha cadastrada para comparar.")]
    for secao, modo in (parametros.get("secoes") or {}).items():
        ficha_secao = _sem_cabecalho(ctx.ficha_sections.get(secao, ""), secao)
        plano_secao = _sem_cabecalho(ctx.sections.get(secao, ""), secao)
        resultado = compare_section_text(ficha_secao, plano_secao)
        if resultado.get("comparable") and _ficha_generica(ficha_secao, plano_secao):
            achados.append(achado("nao_medivel", f"{secao}: a ficha traz texto curto e genérico "
                                  f"({len(_fold(ficha_secao).split())} palavras) e o plano o detalha; "
                                  f"a comparação literal não se aplica — conferir.", secao=secao))
            continue
        if resultado.get("comparable"):


            resultado["missing_runs"] = [r for r in resultado["missing_runs"]
                                         if _conteudo(r) and not _institucional(r, ctx.boilerplate)]
            resultado["missing_words"] = sum(len(r.split()) for r in resultado["missing_runs"])
        if resultado.get("comparable") and modo == "contem":


            plano = _fold(ctx.sections.get(secao, ""))
            resultado["missing_runs"] = [r for r in resultado["missing_runs"] if r not in plano]
            resultado["missing_words"] = sum(len(r.split()) for r in resultado["missing_runs"])
        if not resultado.get("comparable"):
            achados.append(achado("nao_medivel", f"{secao}: {resultado.get('reason')}.", secao=secao))
        elif resultado["missing_runs"]:
            trechos = "; ".join(f"\"{r[:120]}\"" for r in resultado["missing_runs"][:3])
            achados.append(achado(
                "problema", f"{secao}: {resultado['missing_words']} de {resultado['ficha_words']} "
                f"palavras da ficha não aparecem no plano ({'deve ser igual' if modo == 'igual' else 'deve conter'}). "
                f"Trechos da ficha ausentes: {trechos}.", secao=secao,
                similaridade=round(resultado["similarity"], 3)))
        else:
            achados.append(achado("conforme", f"{secao}: todo o texto da ficha está no plano.", secao=secao))
    return achados


_ROTULO_E_FUNCIONAIS = {
    "o", "a", "os", "as", "e", "de", "da", "do", "das", "dos", "em", "no", "na", "que", "um", "uma",
    "objetivo", "objetivos", "geral", "gerais", "especifico", "especificos", "ementa", "programa",
    "justificativa", "sao", "ser", "e", "ao", "aos", "para", "com", "pagina"}


def _conteudo(trecho: str) -> bool:
    palavras = {p for p in trecho.split()
                if len(p) > 2 and not any(c.isdigit() for c in p)} - _ROTULO_E_FUNCIONAIS
    return len(palavras) >= 2


def _institucional(trecho: str, boilerplate: dict) -> bool:
    from verificacao.fichas import trigramas
    if not boilerplate:
        return False
    tri = trigramas(trecho)
    if tri and len(tri & boilerplate.get("trigramas", set())) / len(tri) >= 0.5:
        return True

    palavras = [p for p in trecho.split() if not p.isdigit() and len(p) > 2]
    comuns = boilerplate.get("palavras", set())
    return bool(palavras) and sum(p in comuns for p in palavras) / len(palavras) >= 0.7


def _sem_cabecalho(texto: str, secao: str) -> str:
    texto = re.sub(r"^\s*\d+\s*[.)-]?\s*[A-ZÇÃÕÁÉÍÓÚ ]{4,}\s*\n", "", texto or "", count=1)
    return re.sub(r"(?im)^\s*(objetivos?\s+)?(geral|espec[íi]ficos?)\s*:", " ", texto)


def _ficha_generica(ficha: str, plano: str) -> bool:
    palavras_ficha = set(_fold(ficha).split())
    palavras_plano = set(_fold(plano).split())
    if not palavras_ficha or len(_fold(ficha).split()) > 25:
        return False
    return len(palavras_ficha & palavras_plano) / len(palavras_ficha) < 0.3


@verificador("bibliografia_ficha")
def bibliografia_ficha(ctx: Contexto, parametros: dict) -> list[dict]:
    if not ctx.ficha_text:
        return [achado("nao_medivel", "Sem ficha cadastrada para comparar.")]
    cobertura = compare_bibliography(ctx.ficha_sections.get("bibliografia", ""), ctx.plan_text)
    if not cobertura["expected"]:
        return [achado("nao_medivel", "Bibliografia da ficha não pôde ser isolada.")]
    if cobertura["missing"]:
        return [achado("problema", f"{len(cobertura['missing'])} de {cobertura['expected']} "
                       f"referências da ficha não localizadas no plano: "
                       + "; ".join(m[:100] for m in cobertura["missing"][:5]), secao="bibliografia")]
    return [achado("conforme", f"As {cobertura['expected']} referências da ficha estão no plano.")]


@verificador("bibliografia_destaque")
def bibliografia_destaque(ctx: Contexto, parametros: dict) -> list[dict]:
    medida = highlight_titles(ctx.pages)
    if not medida.get("measurable"):
        return [achado("nao_medivel", f"Destaque não medível: {medida.get('reason')}.")]
    sem = medida["entries"] - medida["with_highlight"]
    if sem or not medida["consistent"]:
        partes = []
        if sem:
            partes.append(f"{sem} de {medida['entries']} referências sem negrito nem itálico no título")
        if not medida["consistent"]:
            partes.append(f"mistura de estilos ({', '.join(medida['styles_used'])})")
        nota = (" Sublinhado não é medível nos spans do PDF." if medida.get("underline_not_measurable") else "")
        return [achado("problema", "; ".join(partes) + "." + nota, secao="bibliografia",
                       evidencias=[ctx.evidencia(t) for t in medida.get("without_highlight", [])[:3]])]
    return [achado("conforme", f"Todas as {medida['entries']} referências com destaque "
                   f"({', '.join(medida['styles_used'])}), estilo único.")]


_DISPONIVEL = re.compile(r"Dispon[ií]vel\s+em\s*:\s*(.+?)(?=\.?\s*Acesso\s+em)", re.I | re.S)


def urls_abnt(texto: str) -> list[dict]:
    saida = []


    texto = re.sub(r"(?m)^.*\bpg\.\s*\d+\s*$|\[Página \d+\]", " ", texto or "")
    for m in _DISPONIVEL.finditer(texto):
        bruto = re.sub(r"\s+", "", m.group(1)).rstrip(".")
        esquema_m = re.search(r"([^\W\d_]{1,6})://", bruto)
        if not esquema_m:
            continue
        esquema, resto = esquema_m.group(1), bruto[esquema_m.end():]
        valida = esquema in ("http", "https")
        reparada = ("https" if esquema.endswith("s") else "http") + "://" + resto
        saida.append({"impressa": m.group(1).strip(), "valida": valida, "url": reparada})
    return saida


@verificador("links_bibliografia")
def links_bibliografia(ctx: Contexto, parametros: dict) -> list[dict]:
    from utils.link_checker import extract_urls
    texto = ctx.sections.get("bibliografia", "")
    abnt = urls_abnt(texto)
    malformadas = [u for u in abnt if not u["valida"]]
    urls = extract_urls(texto, max_urls=40)
    for u in abnt:
        if _compacto(u["url"]) not in {_compacto(x) for x in urls}:
            urls.append(u["url"])
    anotados = [l if isinstance(l, str) else l.get("uri") for p in ctx.pages for l in (p.get("links") or [])]
    anotados = [u for u in anotados if u and u.startswith("http")]
    compactos = {_compacto(u) for u in urls}
    for uri in anotados:


        if _compacto(uri) not in compactos and _compacto(uri)[:30] in _compacto(texto):
            urls.append(uri)
            compactos.add(_compacto(uri))
    if not urls:
        return [achado("conforme", "Nenhum link na bibliografia.")]
    achados = []
    if malformadas:
        achados.append(achado(
            "problema", f"{len(malformadas)} URL(s) da bibliografia estão malformadas no texto do PDF "
            f"(ao copiar, o endereço sai inválido, ex.: \"{re.sub(r'\\s+', ' ', malformadas[0]['impressa'])[:70]}\"), "
            f"e o documento não tem hyperlink clicável para elas.", secao="bibliografia",
            evidencias=[ctx.evidencia(u["impressa"]) for u in malformadas[:3]]))
    if ctx.check_urls is None:
        return achados + [achado("nao_medivel", f"{len(urls)} links não verificados (verificação de rede desligada).")]
    resultados = ctx.check_urls(urls)
    quebrados = [r for r in resultados if r["category"] == "missing"]
    duvidosos = [r for r in resultados if r["category"] in ("unverified", "blocked")]
    if quebrados:
        achados.append(achado("problema", f"{len(quebrados)} de {len(urls)} links respondem "
                              f"como inexistentes (404/410).", secao="bibliografia",
                              evidencias=[{"trecho": r["url"], "pagina": ctx.pagina(r["url"])} for r in quebrados]))
    if duvidosos:
        achados.append(achado("nao_medivel", f"{len(duvidosos)} links sem resposta conclusiva "
                              f"(tempo esgotado ou bloqueio).", secao="bibliografia",
                              urls=[r["url"] for r in duvidosos]))
    return achados or [achado("conforme", f"Os {len(urls)} links da bibliografia respondem.")]


def _tabela(parametros):
    linhas = [tuple(l) for l in parametros.get("tabela_aae") or []]
    if not linhas:
        raise ValueError("tabela_aae ausente no cadastro")
    minutos = {round(h * 60 / ha, 6) for h, ha, _ in linhas}
    if len(minutos) != 1:
        raise ValueError("tabela_aae com durações de hora-aula inconsistentes")
    return linhas, minutos.pop()


def ch_ficha_confiavel(campos: dict) -> bool:
    valores = [(campos.get(k) or {}).get("ficha") for k in ("ch_teorica", "ch_pratica", "ch_total")]
    return all(v and str(v).isdigit() for v in valores) and int(valores[0]) + int(valores[1]) == int(valores[2])


def _ch_total_horas(ctx):
    fatos = identification_facts(ctx.ficha_text, ctx.sections.get("identificacao", ""), [])
    campos = fatos.get("fields") or {}
    campo = campos.get("ch_total") or {}
    candidatos = ([campo.get("ficha")] if ch_ficha_confiavel(campos) else []) + [campo.get("plano")]
    for valor in candidatos:
        if valor and str(valor).isdigit() and int(valor) > 0:
            return int(valor)
    return None


def _declarado(ctx, componentes, min_por_ha=None):
    if (ctx.fatos.get("descartados") or {}).get("carga_declarada"):
        return None, []
    total, trechos = 0, []
    for item in ctx.fatos.get("carga_declarada", []):
        if item["componente"] not in componentes:
            continue
        if item.get("horas_aula") == "nao_verificado":
            return None, []
        if isinstance(item.get("horas_aula"), (int, float)):
            total += item["horas_aula"]
            trechos.append(item["trecho"])
            continue
        horas = item.get("horas")
        if horas is None:
            continue
        if horas == "nao_verificado" or not isinstance(horas, (int, float)) or not min_por_ha:
            return None, []
        total += horas * 60 / min_por_ha
        trechos.append(item["trecho"])
    if isinstance(total, float) and total.is_integer():
        total = int(total)
    return total, trechos


def _lista_incompleta(ctx, chave) -> bool:
    return bool((ctx.fatos.get("descartados") or {}).get(chave))


@verificador("integralizacao_carga_horaria")
def integralizacao_carga_horaria(ctx: Contexto, parametros: dict) -> list[dict]:
    linhas, min_por_ha = _tabela(parametros)
    calendario = Calendario(parametros["periodos"], parametros.get("feriados", []))
    horas = _ch_total_horas(ctx)
    if horas is None:
        return [achado("nao_medivel", "Carga horária total da disciplina não identificada.")]
    linha = next((l for l in linhas if l[0] == horas), None)
    total_ha = linha[1] if linha else round(horas * 60 / min_por_ha)
    todas = ctx.fatos.get("aulas_regulares", [])
    aulas = [a for a in todas if a.get("dia_semana") in DIAS and _duracao(a)]
    if not aulas:
        return [achado("nao_medivel", "Dias e horários das aulas regulares não identificados.")]


    if len(aulas) < len(todas) or _lista_incompleta(ctx, "aulas_regulares"):
        return [achado("nao_medivel", "Parte das aulas regulares extraída sem confirmação no texto.",
                       evidencias=[ctx.evidencia(a["trecho"]) for a in todas])]
    por_dia = calendario.aulas_por_dia_semana()
    capacidade, memoria = 0, []
    for aula in aulas:
        ha_por_encontro = math.floor(_duracao(aula) / min_por_ha)
        encontros = por_dia[aula["dia_semana"]]
        capacidade += ha_por_encontro * encontros
        memoria.append(f"{aula['dia_semana']} {aula['inicio']}–{aula['fim']}: "
                       f"{ha_por_encontro} h-a × {encontros} encontros")
    complemento, trechos_comp = _declarado(ctx, {"aae", "aula_extra"}, min_por_ha)
    presencial, trechos_pres = _declarado(ctx, {"presencial"}, min_por_ha)
    if complemento is None or presencial is None:
        return [achado("nao_medivel", "Carga horária declarada extraída sem confirmação no texto.")]
    necessario = max(0, total_ha - capacidade)
    base = (f"Disciplina de {horas} h = {total_ha} h-a. Horário regular comporta {capacidade} h-a "
            f"({'; '.join(memoria)}).")
    evid = [ctx.evidencia(t) for t in trechos_pres + trechos_comp] + [ctx.evidencia(a["trecho"]) for a in aulas]
    achados = []
    if presencial and presencial > capacidade:
        achados.append(achado("problema", base + f" O plano declara {presencial} h-a presenciais, "
                              f"acima do que o horário comporta.", evidencias=evid,
                              capacidade=capacidade, total_ha=total_ha))
    if capacidade + complemento < total_ha:
        achados.append(achado("problema", base + f" Complementação necessária: {necessario} h-a; "
                              f"declarada: {complemento} h-a (AAE/aulas extras). O plano precisa "
                              f"descrever a estratégia de complementação: aulas extras (em que "
                              f"horário) ou outras AAEs.", evidencias=evid,
                              capacidade=capacidade, total_ha=total_ha, complemento=complemento))
    return achados or [achado("conforme", base + f" Complementação declarada: {complemento} h-a.",
                              evidencias=evid)]


@verificador("aae_maximo")
def aae_maximo(ctx: Contexto, parametros: dict) -> list[dict]:
    linhas, min_por_ha = _tabela(parametros)
    horas = _ch_total_horas(ctx)
    linha = next((l for l in linhas if l[0] == horas), None)
    if not linha:
        return [achado("nao_medivel", f"Carga de {horas} h fora da tabela de AAE.")]
    aae, trechos = _declarado(ctx, {"aae"}, min_por_ha)
    if aae is None:
        return [achado("nao_medivel", "AAE declarada extraída sem confirmação no texto.")]
    if aae > linha[2]:
        return [achado("problema", f"{aae} h-a de AAE declaradas; máximo aprovado para {horas} h é "
                       f"{linha[2]} h-a.", evidencias=[ctx.evidencia(t) for t in trechos])]
    return [achado("conforme", f"AAE declarada ({aae} h-a) dentro do máximo de {linha[2]} h-a.")]


@verificador("detalhamento_carga_pratica")
def detalhamento_carga_pratica(ctx: Contexto, parametros: dict) -> list[dict]:
    fatos = identification_facts(ctx.ficha_text, ctx.sections.get("identificacao", ""), [])
    campos = fatos.get("fields") or {}
    campo = campos.get("ch_pratica") or {}
    origem = ((campo.get("ficha"),) if ch_ficha_confiavel(campos) else ()) + (campo.get("plano"),)
    pratica = next((int(v) for v in origem if v and str(v).isdigit()), None)
    if pratica is None:
        return [achado("nao_medivel", "CH prática não identificada.")]
    if pratica == 0:
        return [achado("conforme", "Disciplina sem CH prática.")]
    metodologia = [i for i in ctx.fatos.get("carga_declarada", [])
                   if i["componente"] == "pratica" and _compacto(i["trecho"]) in _compacto(ctx.sections.get("metodologia", ""))]
    if not metodologia:
        return [achado("problema", f"A disciplina tem {pratica} h de CH prática, mas a metodologia "
                       f"não discrimina a carga horária prática.", secao="metodologia")]
    return [achado("conforme", "A metodologia discrimina a carga horária prática.",
                   evidencias=[ctx.evidencia(metodologia[0]["trecho"])])]


@verificador("atendimento_completo")
def atendimento_completo(ctx: Contexto, parametros: dict) -> list[dict]:
    minimo = float(parametros["horas_minimas"]) * 60
    fixos = [a for a in ctx.fatos.get("atendimento", []) if a.get("presencial") and not a.get("somente_com_agendamento")]
    if not ctx.fatos.get("atendimento"):
        return [achado("problema", "O plano não informa horário de atendimento ao discente.",
                       secao="metodologia")]
    if not fixos:
        return [achado("problema", "Atendimento presencial só mediante agendamento, sem horário fixo.",
                       evidencias=[ctx.evidencia(a["trecho"]) for a in ctx.fatos["atendimento"]])]
    faltas = []
    if any(a.get("dia_semana") is None for a in fixos):
        faltas.append("dia da semana")
    if any(_duracao(a) is None for a in fixos):
        faltas.append("horário")
    if all(a.get("local") in (None, "") for a in fixos):
        faltas.append("local (sala)")
    duracao = sum(_duracao(a) or 0 for a in fixos)
    evid = [ctx.evidencia(a["trecho"]) for a in fixos]
    achados = []
    if faltas:
        achados.append(achado("problema", "Atendimento presencial sem " + ", ".join(faltas) + ".",
                              evidencias=evid))
    if all(_duracao(a) is not None for a in fixos) and duracao < minimo:
        achados.append(achado("problema", f"Atendimento semanal de {duracao} min; mínimo {int(minimo)} min.",
                              evidencias=evid))
    return achados or [achado("conforme", f"Atendimento com dia, horário e local ({duracao} min/semana).",
                              evidencias=evid)]


def _intervalos(planos):
    for plano in planos:
        for a in plano["fatos"].get("atendimento", []):
            if a.get("presencial") and not a.get("somente_com_agendamento") and a.get("dia_semana") in DIAS:
                inicio, fim = _minutos(a.get("inicio")), _minutos(a.get("fim"))
                if inicio is not None and fim is not None and fim > inicio:
                    yield a["dia_semana"], inicio, fim


def _uniao(intervalos):
    total = 0
    por_dia = {}
    for dia, inicio, fim in intervalos:
        por_dia.setdefault(dia, []).append((inicio, fim))
    for faixas in por_dia.values():
        faixas.sort()
        atual_i, atual_f = faixas[0]
        for inicio, fim in faixas[1:]:
            if inicio <= atual_f:
                atual_f = max(atual_f, fim)
            else:
                total += atual_f - atual_i
                atual_i, atual_f = inicio, fim
        total += atual_f - atual_i
    return total


@verificador("atendimento_total_docente")
def atendimento_total_docente(ctx: Contexto, parametros: dict) -> list[dict]:
    minimo = float(parametros["horas_minimas_por_disciplina"]) * 60
    planos = ctx.planos_do_docente
    if not ctx.fatos.get("docente"):
        return [achado("nao_medivel", "Docente não identificado; cruzamento entre planos não feito.")]
    if not ctx.semestre:


        return [achado("nao_medivel", "Semestre não identificado; cruzamento entre planos não feito.")]
    if len(planos) < 2:
        return [achado("conforme", "Nenhum outro plano do mesmo docente cadastrado no semestre.",
                       planos_cruzados=len(planos))]
    sem_horario = [p["arquivo"] or p["codigo_disciplina"] for p in planos if not list(_intervalos([p]))]
    if sem_horario:


        return [achado("nao_medivel", "Cruzamento não feito: sem horário fixo de atendimento em "
                       + ", ".join(sem_horario) + ".", planos_cruzados=len(planos))]
    total = _uniao(_intervalos(planos))
    exigido = minimo * len(planos)
    outros = [p["arquivo"] or p["codigo_disciplina"] for p in planos if p["plano_sha256"] != ctx.plano_sha256]
    if total < exigido:
        return [achado("problema", f"O docente tem {len(planos)} disciplinas no semestre e "
                       f"{total} min de atendimento distintos no total (exigido: {int(exigido)} min). "
                       f"Horários coincidem com: {', '.join(outros)}.",
                       evidencias=[ctx.evidencia(a["trecho"]) for a in ctx.fatos.get("atendimento", [])],
                       planos_cruzados=outros)]
    return [achado("conforme", f"{total} min de atendimento distintos para {len(planos)} disciplinas.",
                   planos_cruzados=outros)]


@verificador("tdic_acesso")
def tdic_acesso(ctx: Contexto, parametros: dict) -> list[dict]:
    plataformas = ctx.fatos.get("plataformas", [])
    if not plataformas:
        return [achado("conforme", "O plano não prevê TDIC (critério considerado contemplado).")]
    sem = [p for p in plataformas if p.get("forma_de_acesso") in (None, "")]
    duvida = [p for p in plataformas if p.get("forma_de_acesso") == "nao_verificado"]
    if sem:
        return [achado("problema", "Plataforma(s) sem forma de acesso nem de divulgação: "
                       + ", ".join(sorted({p["nome"] for p in sem})) + ".",
                       evidencias=[ctx.evidencia(p["trecho"]) for p in sem])]
    if duvida:
        return [achado("nao_medivel", "Forma de acesso extraída não confirmada no texto.")]
    return [achado("conforme", "Todas as plataformas com forma de acesso: "
                   + "; ".join(f"{p['nome']}: {p['forma_de_acesso'][:60]}" for p in plataformas) + ".")]


@verificador("atividades_avaliativas")
def atividades_avaliativas(ctx: Contexto, parametros: dict) -> list[dict]:
    minimo = int(parametros.get("minimo_atividades", 0))
    atividades = ctx.fatos.get("atividades_avaliativas", [])
    if _lista_incompleta(ctx, "atividades_avaliativas"):
        return [achado("nao_medivel", "Parte das atividades avaliativas não foi confirmada no texto.")]
    if len(atividades) < minimo:
        return [achado("problema", f"{len(atividades)} atividade(s) avaliativa(s) identificada(s); "
                       f"mínimo {minimo}.", secao="avaliacao")]
    elementos = parametros.get("elementos") or {}
    faltas = {}
    for atividade in atividades:
        for campo, rotulo in elementos.items():
            if atividade.get(campo) in (None, ""):
                faltas.setdefault(rotulo, []).append(atividade["nome"])
    if faltas:
        return [achado("problema", "Elementos ausentes na descrição das atividades: " + "; ".join(
            f"{rotulo} ({', '.join(nomes[:4])}{'…' if len(nomes) > 4 else ''})" for rotulo, nomes in faltas.items())
            + ".", secao="avaliacao", evidencias=[ctx.evidencia(a["trecho"]) for a in atividades[:3]],
            faltas=faltas)]
    return [achado("conforme", f"{len(atividades)} atividades com todos os elementos exigidos.")]


@verificador("pontuacao_avaliacoes")
def pontuacao_avaliacoes(ctx: Contexto, parametros: dict) -> list[dict]:
    total_exigido, maximo = float(parametros["pontos_total"]), float(parametros["pontos_max_por_atividade"])
    atividades = ctx.fatos.get("atividades_avaliativas", [])
    pontos = [a.get("pontos") for a in atividades]
    if _lista_incompleta(ctx, "atividades_avaliativas") or not atividades or any(not isinstance(p, (int, float)) for p in pontos):
        return [achado("nao_medivel", "Pontuação de alguma atividade não confirmada no texto.")]
    achados = []
    acima = [a for a in atividades if a["pontos"] > maximo]
    if acima:
        achados.append(achado("problema", "Atividade(s) acima de " f"{maximo:g} pontos: "
                              + ", ".join(f"{a['nome']} ({a['pontos']:g})" for a in acima) + ".",
                              evidencias=[ctx.evidencia(a["trecho"]) for a in acima]))
    soma = sum(pontos)
    if abs(soma - total_exigido) > 1e-6:
        achados.append(achado("problema", f"As atividades somam {soma:g} pontos; devem somar "
                              f"{total_exigido:g}.", evidencias=[ctx.evidencia(a["trecho"]) for a in atividades]))
    return achados or [achado("conforme", f"{len(atividades)} atividades somam {soma:g} pontos, "
                              f"nenhuma acima de {maximo:g}.")]


@verificador("recuperacao")
def recuperacao(ctx: Contexto, parametros: dict) -> list[dict]:
    minimo = int(parametros.get("minimo_atividades", 0))
    itens = ctx.fatos.get("recuperacao", [])
    if _lista_incompleta(ctx, "recuperacao"):
        return [achado("nao_medivel", "Recuperação extraída sem confirmação no texto.")]
    if len(itens) < minimo:
        return [achado("problema", "O plano não prevê atividade de recuperação de aprendizagem.",
                       secao="avaliacao")]
    if not itens:
        return [achado("nao_medivel", "Sem atividade de recuperação para descrever.")]
    elementos = parametros.get("elementos") or {}
    faltas = {rotulo for item in itens for campo, rotulo in elementos.items()
              if campo != "uso_na_nota_final" and item.get(campo) in (None, "")}
    if "uso_na_nota_final" in elementos and all(
            item.get("pontos") is None and item.get("uso_na_nota_final") in (None, "nao_informado")
            for item in itens):
        faltas.add(elementos["uso_na_nota_final"])
    duvida = any("nao_verificado" in (item.get(c) for c in elementos) for item in itens)
    evid = [ctx.evidencia(i["trecho"]) for i in itens]
    if faltas:
        return [achado("problema", "Recuperação sem: " + ", ".join(sorted(faltas)) + ".",
                       secao="avaliacao", evidencias=evid)]
    if duvida:
        return [achado("nao_medivel", "Elemento da recuperação extraído mas não confirmado no texto.",
                       evidencias=evid)]
    return [achado("conforme", "Recuperação descrita com os elementos exigidos.", evidencias=evid)]


_DATA = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b")


@verificador("datas_calendario")
def datas_calendario(ctx: Contexto, parametros: dict) -> list[dict]:
    calendario = Calendario(parametros["periodos"], parametros.get("feriados", []))
    ultimo = parse_data(parametros["ultimo_dia"])
    fora, feriado = [], []
    for secao in ("metodologia", "avaliacao"):
        for m in _DATA.finditer(ctx.sections.get(secao, "")):
            dia, mes = int(m.group(1)), int(m.group(2))
            if not (1 <= dia <= 31 and 1 <= mes <= 12):
                continue
            ano = m.group(3)
            ano = (int(ano) + 2000 if int(ano) < 100 else int(ano)) if ano else calendario.ano_de(dia, mes)
            data = parse_data(f"{dia}/{mes}/{ano}") if ano else None
            if data is None:
                continue
            contexto = ctx.sections[secao][max(0, m.start() - 60): m.end() + 40]
            if data in calendario.feriados:
                feriado.append((m.group(0), contexto))
            elif ultimo and data > ultimo:
                fora.append((m.group(0), contexto))
    achados = []
    if feriado:
        achados.append(achado("problema", "Atividade(s) em feriado/recesso: "
                              + ", ".join(sorted({d for d, _ in feriado})) + ".",
                              evidencias=[ctx.evidencia(c) for _, c in feriado[:3]]))
    if fora:
        achados.append(achado("problema", f"Data(s) após o último dia letivo ({parametros['ultimo_dia']}): "
                              + ", ".join(sorted({d for d, _ in fora})) + ".",
                              evidencias=[ctx.evidencia(c) for _, c in fora[:3]]))
    return achados or [achado("conforme", "Nenhuma data em feriado ou após o último dia letivo.")]


@verificador("cronograma_conteudo")
def cronograma_conteudo(ctx: Contexto, parametros: dict) -> list[dict]:
    cronograma = ctx.fatos.get("cronograma") or {}
    if not cronograma.get("existe"):
        return [achado("problema", "O plano não apresenta cronograma de atividades.", secao="metodologia")]
    if cronograma.get("discrimina_conteudo_por_aula") == "nao_verificado":
        return [achado("nao_medivel", "Cronograma extraído mas não confirmado no texto.")]
    if not cronograma.get("discrimina_conteudo_por_aula"):
        return [achado("problema", "O cronograma não discrimina o conteúdo abordado por aula/data.",
                       evidencias=[ctx.evidencia(cronograma.get("trecho"))])]
    return [achado("conforme", "Cronograma discrimina o conteúdo por aula/data.")]


@verificador("secoes_modelo")
def secoes_modelo(ctx: Contexto, parametros: dict) -> list[dict]:
    exigidas = parametros.get("secoes") or []
    ausentes = [s for s in exigidas if not (ctx.sections.get(s) or "").strip()]
    if ausentes:
        return [achado("problema", "Seções do modelo ausentes ou vazias: " + ", ".join(ausentes) + ".")]
    return [achado("conforme", "Todas as seções do modelo estão presentes.")]


@verificador("secao_preenchida")
def secao_preenchida(ctx: Contexto, parametros: dict) -> list[dict]:
    achados = []
    for secao in parametros.get("secoes") or []:
        corpo = _sem_cabecalho(ctx.sections.get(secao, ""), secao)
        palavras = len(_fold(corpo).split())
        if palavras < 5:
            achados.append(achado("problema", f"{secao}: seção ausente ou vazia.", secao=secao))
        else:
            achados.append(achado("conforme", f"{secao}: preenchida ({palavras} palavras).", secao=secao))
    return achados
