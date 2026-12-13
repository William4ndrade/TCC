from __future__ import annotations

import json
import re
import unicodedata

from verificacao.calendario import DIAS

VERSAO_EXTRACAO = "2026-10-08.4"

_DIA = {"type": ["string", "null"], "enum": [*DIAS, None]}
_HORA = {"type": ["string", "null"], "description": "HH:MM, 24h"}
_TXT = {"type": ["string", "null"]}
_NUM = {"type": ["number", "null"]}
_TRECHO = {"type": "string", "description": "cópia literal do plano de onde o fato saiu"}


def _obj(**props):
    return {"type": "object", "additionalProperties": False,
            "properties": props, "required": list(props)}


SCHEMA_EXTRACAO = _obj(
    docente=_obj(nome=_TXT, trecho=_TXT),
    aulas_regulares={"type": "array", "items": _obj(
        dia_semana=_DIA, inicio=_HORA, fim=_HORA, trecho=_TRECHO)},
    carga_declarada={"type": "array", "items": _obj(
        componente={"type": "string", "enum": ["presencial", "aae", "aula_extra", "teorica",
                                                "pratica", "total", "outro"]},
        unidade={"type": "string", "enum": ["horas_aula", "horas", "pontos", "outra"]},
        repete_quantidade_ja_listada={"type": "boolean"},
        horas_aula=_NUM, horas=_NUM, descricao=_TXT, trecho=_TRECHO)},
    atendimento={"type": "array", "items": _obj(
        dia_semana=_DIA, inicio=_HORA, fim=_HORA, local=_TXT,
        presencial={"type": "boolean"}, somente_com_agendamento={"type": "boolean"},
        trecho=_TRECHO)},
    plataformas={"type": "array", "items": _obj(
        nome={"type": "string"}, forma_de_acesso=_TXT, trecho=_TRECHO)},
    atividades_avaliativas={"type": "array", "items": _obj(
        nome={"type": "string"}, tipo=_TXT, data=_TXT, horario=_TXT, pontos=_NUM,
        forma_entrega=_TXT, criterio_correcao=_TXT, trecho=_TRECHO)},
    regra_nota_final=_obj(texto=_TXT, trecho=_TXT),
    recuperacao={"type": "array", "items": _obj(
        descricao={"type": "string"}, data=_TXT, horario=_TXT, pontos=_NUM,
        uso_na_nota_final={"type": "string", "enum": [
            "substitui_nota", "soma_a_nota", "media_com_nota", "define_nota_final",
            "limita_nota_final", "nao_informado"]},
        trecho_uso_na_nota=_TXT, trecho=_TRECHO)},
    cronograma=_obj(existe={"type": "boolean"}, discrimina_conteudo_por_aula={"type": "boolean"},
                    trecho=_TXT),
)

SYSTEM_EXTRACAO = (
    "Você transcreve fatos de um plano de ensino para campos estruturados. Não avalia, "
    "não julga conformidade, não completa lacunas. Regras:\n"
    "1. Todo item tem 'trecho': copie do plano, literalmente, a frase de onde o fato saiu.\n"
    "2. Campos descritivos (local, forma_de_acesso, forma_entrega, criterio_correcao, "
    "tipo, data, horario) também são cópias literais de parte do "
    "plano; nunca resuma nem reescreva.\n"
    "3. Se o plano não informa um dado, use null. Não deduza de contexto nem de hábito.\n"
    "4. Horários em HH:MM (\"11h00\" vira \"11:00\"). Dias da semana sem acento: segunda, "
    "terca, quarta, quinta, sexta, sabado.\n"
    "5. aulas_regulares: um item por dia da semana com aula no horário regular.\n"
    "6. carga_declarada: cada quantidade de horas/horas-aula que o plano declara, com o "
    "componente a que se refere. presencial = atividades/aulas presenciais no horário "
    "regular (inclusive quando o plano as chama só de 'Atividades'); aae = atividades "
    "acadêmicas extras, assíncronas ou extraclasse; aula_extra = SOMENTE aulas presenciais "
    "que o plano diz explicitamente serem extras/reposição fora do horário regular; teorica, "
    "pratica e total = as cargas da identificação ou da divisão teórica/prática; outro = "
    "qualquer outra. O 'trecho' deve conter o número declarado. unidade: a unidade que o "
    "plano usa para esse número; pontos de avaliação ('AAE: 20 pontos') têm unidade=pontos e "
    "NÃO são carga horária. repete_quantidade_ja_listada=true quando o número só repete, em "
    "outro lugar do plano, uma carga já registrada (ex.: a metodologia declara 'AAE: 12 "
    "horas/aula' e a avaliação diz 'AAE equivalentes a 12 horas-aula'): é a mesma carga, "
    "não uma segunda.\n"
    "7. atendimento: horários de atendimento ao discente. somente_com_agendamento=true só "
    "se NÃO houver horário fixo e o atendimento depender de agendamento. local: SOMENTE a "
    "identificação do lugar (ex.: 'sala 1A410', 'Laboratório 2'); rótulos ('Horário de "
    "atendimento:') e expressões que não identificam o lugar ('em minha sala', 'na sala do "
    "professor') não são local — use null. O local costuma vir em linha própria logo após o "
    "horário ('Local: sala docente 1A411'): procure no bloco do atendimento e inclua essa "
    "linha no 'trecho'.\n"
    "8. plataformas: um item por ambiente virtual de ensino ou comunicação da disciplina "
    "(Teams, Moodle, Google Classroom, site da disciplina...). Não inclua e-mail, softwares "
    "usados nas aulas (IDE, Git, editores), livros ou materiais. Se o 'site da disciplina' "
    "é uma plataforma já listada (ex.: 'Site da disciplina: Plataforma MS Teams'), é UM item "
    "só. forma_de_acesso: link, nome/código da equipe, chave de inscrição, ou a "
    "frase que diz como o acesso será divulgado (ex.: 'chave informada na primeira aula'), "
    "procurando no plano inteiro; null se o plano só cita o nome. Frase que só diz o que "
    "será feito ou disponibilizado na plataforma ('trabalhos disponibilizados pelo Teams') "
    "NÃO é forma de acesso.\n"
    "9. atividades_avaliativas: cada atividade que compõe a nota — por pontos ou por peso "
    "(prova substitutiva e recuperação NÃO entram aqui, entram em recuperacao) "
    "numa fórmula (ex.: 'NF = 0,1*E1 + ...'; nesse caso pontos=null e o trecho é a descrição "
    "da atividade). forma_entrega: como a atividade é entregue ou aplicada — para prova "
    "aplicada em sala, a frase que diz isso (ex.: 'a ser realizada durante aula presencial'). "
    "Quando houver pontuação, o 'trecho' deve contê-la; se ela estiver numa "
    "tabela, copie a linha da tabela, uma célula por linha. recuperacao: "
    "atividades de recuperação de aprendizagem (prova ou trabalho de recuperação, prova "
    "substitutiva). Penalidade ou prazo estendido para entrega atrasada NÃO é recuperação de "
    "aprendizagem. data e horario (de atividades e da recuperação): a data/horário literal, ou "
    "a frase literal que os vincula ao horário regular das aulas ('no horário normal da aula', "
    "'durante aula presencial'). uso_na_nota_final: como a nota da recuperação "
    "entra na nota final, segundo o plano — substitui_nota (substitui alguma nota), "
    "soma_a_nota, media_com_nota, define_nota_final (a nota da recuperação passa a ser a "
    "final), limita_nota_final (a nota final fica limitada, ex.: a 60); nao_informado se o "
    "plano não diz. Quem pode fazer a recuperação e o conteúdo cobrado NÃO dizem como a nota "
    "entra na final. trecho_uso_na_nota: a frase que sustenta a escolha (null se nao_informado).\n"
    "10. cronograma.discrimina_conteudo_por_aula: true se o cronograma associa conteúdo às "
    "datas/aulas."
)


def build_prompt(plan_text: str) -> str:
    return "PLANO DE ENSINO (texto extraído do PDF):\n<<<\n" + plan_text + "\n>>>"


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto or "")
                   if unicodedata.category(c) != "Mn").lower()


def _compacto(texto: str) -> str:
    return re.sub(r"[\W_]+", "", _sem_acento(texto))


def _horarios(texto: str) -> set[str]:
    achados = set()
    for h, m in re.findall(r"(\d{1,2})\s*(?::|h)\s*(\d{2})?", _sem_acento(texto)):
        achados.add(f"{int(h):02d}:{m or '00'}")
    return achados


def _numeros(texto: str) -> set[float]:
    return {float(n.replace(",", ".")) for n in re.findall(r"\d+(?:,\d+)?", texto or "")}


_JANELA_FRAGMENTOS = 400


def _compacto_com_mapa(texto: str) -> tuple[str, list[int]]:
    saida, mapa = [], []
    for i, ch in enumerate(texto or ""):
        for c in _sem_acento(ch):
            if re.match(r"[^\W_]", c):
                saida.append(c)
                mapa.append(i)
    return "".join(saida), mapa


def _numeros_isolados(numeros: list[str], texto: str) -> bool:
    padrao = r"(?<!\d)(?<!\d[.,])" + r"\D{1,3}".join(map(re.escape, numeros)) + r"(?!\d)(?![.,]\d)"
    return re.search(padrao, texto or "") is not None


class Validador:
    def __init__(self, plan_text: str):
        self.texto = plan_text or ""
        self.plano, self._mapa = _compacto_com_mapa(self.texto)
        self.problemas: list[str] = []

    def no_plano(self, trecho: str | None) -> bool:
        compacto = _compacto(trecho or "")
        if compacto.isdigit():
            return _numeros_isolados(re.findall(r"\d+", trecho or ""), self.texto)
        if len(compacto) >= 4 and compacto in self.plano:
            return True
        originais = [f for f in re.split(r"\n+|\s{3,}| \| ", trecho or "") if _compacto(f)]
        fragmentos = [_compacto(f) for f in originais]
        textuais = [f for f in fragmentos if not f.isdigit()]


        numericos = [re.findall(r"\d+", o) for o, f in zip(originais, fragmentos) if f.isdigit()]
        if len(fragmentos) < 2 or not textuais or any(len(f) < 4 for f in textuais):
            return False
        ancora = self.plano.find(textuais[0])
        if ancora < 0 or not self._mapa:
            return False
        inicio, fim = max(0, ancora - _JANELA_FRAGMENTOS), ancora + _JANELA_FRAGMENTOS
        vizinhanca = self.plano[inicio:fim]
        if not all(f in vizinhanca for f in textuais):
            return False
        janela = self.texto[self._mapa[inicio]: self._mapa[min(fim, len(self._mapa)) - 1] + 1]
        return all(_numeros_isolados(nums, janela) for nums in numericos)

    def _descritivo(self, item: dict, campo: str, rotulo: str) -> None:
        valor = item.get(campo)
        if valor is not None and not self.no_plano(valor):
            self.problemas.append(f"{rotulo}.{campo} não localizado no plano: {valor[:80]}")
            item[campo] = "nao_verificado"

    def item(self, item: dict, rotulo: str, *, horas=(), numeros=(), dia=None,
             descritivos=()) -> dict | None:
        trecho = item.get("trecho")
        if not self.no_plano(trecho):
            self.problemas.append(f"{rotulo}: trecho não localizado no plano: {(trecho or '')[:80]}")
            return None
        horarios = _horarios(trecho)
        for campo in horas:
            if item.get(campo) and item[campo] not in horarios:
                self.problemas.append(f"{rotulo}.{campo}={item[campo]} não está no trecho")
                item[campo] = "nao_verificado"
        numeros_trecho = _numeros(trecho)
        for campo in numeros:
            if item.get(campo) is not None and float(item[campo]) not in numeros_trecho:
                self.problemas.append(f"{rotulo}.{campo}={item[campo]} não está no trecho")
                item[campo] = "nao_verificado"
        if dia and item.get(dia) and _sem_acento(item[dia])[:4] not in _sem_acento(trecho):
            self.problemas.append(f"{rotulo}.{dia}={item[dia]} não está no trecho")
            item[dia] = "nao_verificado"
        for campo in descritivos:
            self._descritivo(item, campo, rotulo)
        return item


_SUSTENTA_USO = {
    "substitui_nota": ("substitu",),
    "soma_a_nota": ("soma", "somad", "acrescid", "adicionad"),
    "media_com_nota": ("media",),
    "define_nota_final": ("nota final", "nota da disciplina", "resultado final"),
    "limita_nota_final": ("limit", "restrit", "maxim", "nao podera ser maior", "no maximo", "teto"),
}


def sustenta_uso(uso: str | None, trecho: str | None) -> bool:
    if not uso or not trecho or trecho == "nao_verificado":
        return False
    texto = _sem_acento(trecho)
    return any(pista in texto for pista in _SUSTENTA_USO.get(uso, ()))


_PISTAS_ACESSO = ("http", "www", "link", "chave", "codigo", "equipe", "inscri", "acess", "convite",
                  "e-mail", "email", "@", "divulg", "informad", "enviad", "senha", "cadastr")


def fala_de_acesso(frase: str | None) -> bool:
    return bool(frase) and any(p in _sem_acento(frase) for p in _PISTAS_ACESSO)


SCHEMA_USO_NOTA = _obj(
    frase=_TXT,
    uso_na_nota_final={"type": "string", "enum": [*_SUSTENTA_USO, "nao_informado"]})

SYSTEM_USO_NOTA = (
    "Você lê a seção de avaliação de um plano de ensino e responde a UMA pergunta: qual frase "
    "do texto diz como a nota da atividade de recuperação de aprendizagem entra na nota final "
    "do aluno (se substitui alguma nota, se soma, se faz média, se passa a ser a nota final, "
    "se a nota final fica limitada)? Copie a frase literalmente em 'frase'. Frases que só dizem "
    "quem pode fazer a recuperação, quando ela ocorre ou que conteúdo cobra NÃO respondem à "
    "pergunta. Se nenhuma frase responder, use frase=null e uso_na_nota_final='nao_informado'."
)


def reperguntar_uso_nota(provider, avaliacao: str, validador: "Validador", *, model=None) -> dict:
    from utils.analysis_result import parse_model_json
    resultado = provider.analyze("SEÇÃO DE AVALIAÇÃO:\n<<<\n" + avaliacao + "\n>>>",
                                 schema=SCHEMA_USO_NOTA, system_prompt=SYSTEM_USO_NOTA,
                                 model=model, temperature=0, max_tokens=800)
    resposta = parse_model_json(resultado.text)
    frase, uso = resposta.get("frase"), resposta.get("uso_na_nota_final")
    if uso == "nao_informado" and not frase:
        return {"uso_na_nota_final": "nao_informado", "trecho_uso_na_nota": None}
    if frase and validador.no_plano(frase) and sustenta_uso(uso, frase):
        return {"uso_na_nota_final": uso, "trecho_uso_na_nota": frase}
    return {"uso_na_nota_final": "nao_verificado", "trecho_uso_na_nota": frase}


SCHEMA_AULAS = _obj(aulas_regulares=SCHEMA_EXTRACAO["properties"]["aulas_regulares"])

SYSTEM_AULAS = (
    "Você lê um plano de ensino e responde a UMA pergunta: em que dias da semana e horários "
    "acontecem as aulas no horário regular? Um item por dia da semana, com início e fim em "
    "HH:MM (\"13h10\" vira \"13:10\") e o dia sem acento (segunda, terca, quarta, quinta, "
    "sexta, sabado). Quando a mesma frase dá o horário de vários dias ('às quartas-feiras e "
    "sextas-feiras, de 13:10 às 14:50'), repita o horário em cada dia e use a frase inteira "
    "como 'trecho' de todos eles. O 'trecho' é cópia literal do plano e precisa conter o dia "
    "e os horários. Não inclua horário de atendimento."
)


def _aulas_completas(aulas: list[dict], descartadas: int) -> bool:
    return not descartadas and bool(aulas) and all(
        a.get("dia_semana") in DIAS and a.get("inicio") not in (None, "nao_verificado")
        and a.get("fim") not in (None, "nao_verificado") for a in aulas)


def reperguntar_aulas(provider, plan_text: str, *, model=None) -> list[dict] | None:
    from utils.analysis_result import parse_model_json
    resultado = provider.analyze(build_prompt(plan_text), schema=SCHEMA_AULAS, system_prompt=SYSTEM_AULAS,
                                 model=model, temperature=0, max_tokens=1500)
    v = Validador(plan_text)
    aulas, descartadas = [], 0
    for indice, item in enumerate(parse_model_json(resultado.text).get("aulas_regulares") or []):
        validado = v.item(dict(item), f"aulas_regulares[{indice}]", horas=("inicio", "fim"), dia="dia_semana")
        if validado is None:
            descartadas += 1
        else:
            aulas.append(validado)
    return aulas if _aulas_completas(aulas, descartadas) else None


def validar_extracao(bruto: dict, plan_text: str) -> dict:
    v = Validador(plan_text)
    fatos = {"versao": VERSAO_EXTRACAO}
    docente = bruto.get("docente") or {}
    fatos["docente"] = docente.get("nome") if docente.get("nome") and v.no_plano(docente["nome"]) else None


    fatos["descartados"] = {}

    def lista(chave, **regras):
        saida = []
        for indice, item in enumerate(bruto.get(chave) or []):
            validado = v.item(dict(item), f"{chave}[{indice}]", **regras)
            if validado is not None:
                saida.append(validado)
            else:
                fatos["descartados"][chave] = fatos["descartados"].get(chave, 0) + 1
        return saida

    fatos["aulas_regulares"] = lista("aulas_regulares", horas=("inicio", "fim"), dia="dia_semana")
    fatos["carga_declarada"] = lista("carga_declarada", numeros=("horas_aula", "horas"))


    fatos["carga_fora_da_soma"] = [i for i in fatos["carga_declarada"]
                                   if i.get("unidade") not in (None, "horas_aula", "horas")
                                   or i.get("repete_quantidade_ja_listada")]
    fatos["carga_declarada"] = [i for i in fatos["carga_declarada"] if i not in fatos["carga_fora_da_soma"]]


    vistos, unicos = set(), []
    for item in fatos["carga_declarada"]:
        chave = (_compacto(item["trecho"]), item.get("horas_aula"), item.get("horas"))
        if chave not in vistos:
            vistos.add(chave)
            unicos.append(item)
    fatos["carga_declarada"] = unicos
    fatos["atendimento"] = lista("atendimento", horas=("inicio", "fim"), dia="dia_semana",
                                 descritivos=("local",))
    fatos["plataformas"] = lista("plataformas", descritivos=("forma_de_acesso",))
    for item in fatos["plataformas"]:
        frase = item.get("forma_de_acesso")
        if frase not in (None, "nao_verificado") and not fala_de_acesso(frase):
            v.problemas.append(f"plataformas.forma_de_acesso não fala de acesso: {frase[:80]}")
            item["forma_de_acesso"] = None
    fatos["atividades_avaliativas"] = lista(
        "atividades_avaliativas", numeros=("pontos",),
        descritivos=("tipo", "data", "horario", "forma_entrega", "criterio_correcao"))
    fatos["recuperacao"] = lista("recuperacao", numeros=("pontos",),
                                 descritivos=("data", "horario", "trecho_uso_na_nota"))
    for item in fatos["recuperacao"]:


        if item.get("uso_na_nota_final") not in (None, "nao_informado") and not \
                sustenta_uso(item.get("uso_na_nota_final"), item.get("trecho_uso_na_nota")):
            item["uso_na_nota_final"] = "nao_verificado"
    regra = bruto.get("regra_nota_final") or {}
    fatos["regra_nota_final"] = regra.get("texto") if regra.get("texto") and v.no_plano(
        regra.get("trecho") or regra["texto"]) else None
    cronograma = dict(bruto.get("cronograma") or {})
    if cronograma.get("trecho") and not v.no_plano(cronograma["trecho"]):
        v.problemas.append("cronograma: trecho não localizado no plano")
        cronograma["discrimina_conteudo_por_aula"] = "nao_verificado"
    fatos["cronograma"] = cronograma
    fatos["validacao"] = v.problemas
    return fatos


def extrair(provider, plan_text: str, *, model: str | None = None, cache=None,
            cache_key_fn=None, document_sha256: str = "", avaliacao: str = "") -> dict:
    from utils.analysis_result import parse_model_json

    prompt = build_prompt(plan_text)
    chave = None
    guardado = None
    if cache is not None and cache_key_fn is not None:
        chave = cache_key_fn(provider=provider.id, model=model or provider.default_model or "",
                             system_prompt=SYSTEM_EXTRACAO, prompt=prompt, schema=SCHEMA_EXTRACAO,
                             document_sha256=document_sha256, mode="extracao")
        guardado = cache.get(chave)
    if guardado:
        texto, parametros, de_cache = guardado["text"], guardado["sent_parameters"], True
    else:
        resultado = provider.analyze(prompt, schema=SCHEMA_EXTRACAO, system_prompt=SYSTEM_EXTRACAO,
                                     model=model, temperature=0, max_tokens=12000)
        texto, parametros, de_cache = resultado.text, resultado.sent_parameters, False
        if chave:
            cache.put(chave, provider=provider.id, model=model or provider.default_model or "",
                      result=resultado)
    bruto = parse_model_json(texto)
    fatos = validar_extracao(bruto, plan_text)

    if not _aulas_completas(fatos["aulas_regulares"], (fatos["descartados"] or {}).get("aulas_regulares", 0)):
        refeitas = reperguntar_aulas(provider, plan_text, model=model)
        if refeitas is not None:
            fatos["aulas_regulares"] = refeitas
            fatos["descartados"].pop("aulas_regulares", None)
            fatos["aulas_reperguntadas"] = True
    pendentes = [i for i in fatos["recuperacao"] if i.get("uso_na_nota_final") == "nao_verificado"]
    if pendentes and avaliacao:
        refeito = reperguntar_uso_nota(provider, avaliacao, Validador(plan_text), model=model)
        for item in pendentes:
            item.update(refeito, reperguntado=True)
    fatos["proveniencia"] = {"modelo": parametros.get("resolved_model") or parametros.get("model"),
                             "cache": de_cache, "versao_extracao": VERSAO_EXTRACAO}
    return fatos


__all__ = ["SCHEMA_EXTRACAO", "SYSTEM_EXTRACAO", "extrair", "validar_extracao", "build_prompt"]
