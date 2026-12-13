import re
import hashlib
from utils.analysis_result import SECTIONS


def semester(value):
    if value in (None, ""):
        return None
    if not isinstance(value, str) or not re.fullmatch(r"20\d{2}/[12]", value):
        raise ValueError("Semestre deve usar YYYY/1 ou YYYY/2")
    return value


def validate_requirement(data, source):
    if not isinstance(data, dict) or not source:
        raise ValueError("Fonte de orientação não encontrada")
    quote = data.get("quote", "")
    if not isinstance(quote, str) or len(quote.strip()) < 10:
        raise ValueError("Informe o trecho literal do requisito")
    normalize = lambda text: re.sub(r"\s+", " ", text).strip()
    if normalize(quote) not in normalize(source["full_text"]):
        raise ValueError("Trecho não localizado no documento de origem")
    sections = data.get("sections", [])
    if not sections or not isinstance(sections, list) or any(s not in SECTIONS for s in sections):
        raise ValueError("Informe seções canônicas válidas")
    start, end = semester(data.get("valid_from")), semester(data.get("valid_to"))
    if start and end and start > end:
        raise ValueError("Intervalo de vigência inválido")
    if data.get("reviewed") is not True:
        raise ValueError("O requisito precisa de revisão humana explícita (reviewed=true)")
    title = data.get("title")
    version = data.get("version")
    if not isinstance(title, str) or not title.strip() or not isinstance(version, str) or not version.strip():
        raise ValueError("Título e versão são obrigatórios")
    for key in ("course", "campus", "curriculum"):
        if data.get(key) is not None and not isinstance(data[key], str):
            raise ValueError(f"{key} deve ser texto ou null")
    return {"title": title.strip(), "version": version.strip(), "quote": quote.strip(),
            "source_id": source["public_id"], "source_title": source["title"],
            "source_sha256": hashlib.sha256(source["full_text"].encode()).hexdigest(),
            "sections": sections, "valid_from": start, "valid_to": end,
            "course": data.get("course") or source.get("curso"), "campus": data.get("campus"),
            "curriculum": data.get("curriculum"), "reviewed": True}


def applicable_requirements(requirements, context):
    applicable, unresolved = [], []
    for requirement in requirements:
        missing = False
        excluded = False
        for field in ("course", "campus", "curriculum"):
            expected = requirement.get(field)
            actual = context.get(field)
            if expected and not actual:
                missing = True
            elif expected and expected.casefold() != actual.casefold():
                excluded = True
        period = context.get("semester")
        start, end = requirement.get("valid_from"), requirement.get("valid_to")
        if start or end:
            if not period:
                missing = True
            elif (start and period < start) or (end and period > end):
                excluded = True
        if excluded:
            continue
        (unresolved if missing else applicable).append(requirement)
    return applicable, unresolved
