from __future__ import annotations

import hashlib
import re

from utils.requirements import semester


_EXTENSO = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "três": 3,
            "quatro": 4, "cinco": 5, "seis": 6}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _numeros(text: str) -> set[float]:
    achados = {float(n.replace(",", ".")) for n in re.findall(r"\d+(?:,\d+)?", text)}
    for palavra in re.findall(r"[a-zçãõáéíóúâêô]+", text.lower()):
        if palavra in _EXTENSO:
            achados.add(float(_EXTENSO[palavra]))
    return achados


def _folhas(valor, caminho="parametros"):
    if isinstance(valor, dict):
        for chave, item in valor.items():
            yield from _folhas(item, f"{caminho}.{chave}")
    elif isinstance(valor, (list, tuple)):
        for indice, item in enumerate(valor):
            yield from _folhas(item, f"{caminho}[{indice}]")
    else:
        yield caminho, valor


_UNIDADES = (("pontos", r"pontos?"), ("horas", r"horas?"), ("minutos", r"minutos?"))


def _unidade(caminho: str) -> str | None:
    chave = re.sub(r"\[\d+\]", "", caminho).rsplit(".", 1)[-1]
    return next((rx for nome, rx in _UNIDADES if nome in chave), None)


def _numero_com_unidade(valor: float, unidade: str, texto: str) -> bool:
    formas = [re.escape(f"{valor:g}".replace(".", ","))]
    formas += [re.escape(p) for p, n in _EXTENSO.items() if float(n) == float(valor)]
    padrao = (r"(?<![\w,])(?:" + "|".join(formas) + r")(?![\w,])(?:\s*\([^)]*\))?(?:\s+\S+){0,2}?\s+"
              + unidade + r"\b")
    return re.search(padrao, texto.lower()) is not None


def validar_parametros(parametros: dict, citacoes: list[str]) -> None:
    texto = " ".join(_norm(c) for c in citacoes)
    numeros = _numeros(texto)
    for caminho, valor in _folhas(parametros or {}):
        if isinstance(valor, bool) or valor is None:
            continue
        if isinstance(valor, (int, float)):
            if float(valor) not in numeros:
                raise ValueError(f"{caminho}={valor} não aparece nas fontes citadas")
            unidade = _unidade(caminho)
            if unidade and not _numero_com_unidade(float(valor), unidade, texto):
                raise ValueError(f"{caminho}={valor} aparece nas fontes, mas não como {unidade.rstrip('s?')}s")
        elif isinstance(valor, str) and re.search(r"\d", valor):
            if _norm(valor) not in texto:
                raise ValueError(f"{caminho}='{valor}' não aparece literalmente nas fontes citadas")


def validar_verificacao(data: dict, *, obter_fonte, obter_requisito, verificadores) -> dict:
    if not isinstance(data, dict):
        raise ValueError("Cadastro inválido")
    codigo = data.get("codigo")
    if not isinstance(codigo, str) or not re.fullmatch(r"[a-z][a-z0-9_]{2,60}", codigo):
        raise ValueError("codigo deve ser identificador minúsculo")
    if data.get("verificador") not in verificadores:
        raise ValueError(f"verificador desconhecido: {data.get('verificador')}")
    for chave in ("titulo", "criterio", "version"):
        if not isinstance(data.get(chave), str) or not data[chave].strip():
            raise ValueError(f"{chave} é obrigatório")
    fontes = data.get("fontes") or []
    if not fontes:
        raise ValueError("Informe ao menos uma fonte com trecho literal")
    registradas, citacoes = [], []
    for fonte in fontes:
        quote = _norm(fonte.get("quote", ""))
        if len(quote) < 10:
            raise ValueError("Trecho literal curto demais")
        if fonte.get("source_id"):
            origem = obter_fonte(fonte["source_id"])
            if not origem:
                raise ValueError(f"Fonte {fonte['source_id']} não encontrada")
            if quote not in _norm(origem["full_text"]):
                raise ValueError(f"Trecho não localizado em {origem['title']}: {quote[:60]}")
            registradas.append({"source_id": origem["public_id"], "titulo": origem["title"],
                                "quote": quote,
                                "sha256": hashlib.sha256(origem["full_text"].encode()).hexdigest()})
        elif fonte.get("requisito_id"):
            requisito = obter_requisito(fonte["requisito_id"])
            if not requisito:
                raise ValueError(f"Requisito {fonte['requisito_id']} não encontrado")
            if quote not in _norm(requisito["quote"]):
                raise ValueError("Trecho não pertence ao requisito citado")
            registradas.append({"requisito_id": requisito["id"],
                                "titulo": requisito.get("source_title") or requisito["title"],
                                "quote": quote})
        else:
            raise ValueError("Fonte precisa de source_id ou requisito_id")
        citacoes.append(quote)
    parametros = data.get("parametros") or {}
    validar_parametros(parametros, citacoes)
    inicio, fim = semester(data.get("valid_from")), semester(data.get("valid_to"))
    if inicio and fim and inicio > fim:
        raise ValueError("Intervalo de vigência inválido")
    return {"codigo": codigo, "titulo": data["titulo"].strip(), "criterio": data["criterio"].strip(),
            "verificador": data["verificador"], "parametros": parametros, "fontes": registradas,
            "gravidade": data.get("gravidade", "problema"),
            "course": data.get("course"), "campus": data.get("campus"),
            "curriculum": data.get("curriculum"), "valid_from": inicio, "valid_to": fim,
            "version": data["version"].strip(), "reviewed": data.get("reviewed") is True}
