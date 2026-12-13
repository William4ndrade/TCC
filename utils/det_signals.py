from __future__ import annotations

import re
import unicodedata
from typing import Iterable, Optional


def _norm(text: str) -> str:
    if not text:
        return ""
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return s.lower()


_PANDEMIA_PATTERNS = (
    "pandemia",
    "covid",
    "biosseguran",
    "protocolo.*biosseguran",
    "esquema vacinal",
)

_TDIC_PLATFORMS = (
    "teams",
    "moodle",
    "google classroom",
    "google meet",
    "google sala",
    "zoom",
    "discord",
    "rnp",
    "edisciplina",
    "ufu virtual",
)


_TDIC_URL_RE = re.compile(r"https?://\S{3,}", re.IGNORECASE)


_TDIC_CODE_RE = re.compile(
    r"(?:c[óo]digo|chave|equipe|link)[^:\n]{0,60}:\s*"
    r"([A-Za-z0-9%&=\?\./\-_][A-Za-z0-9%&=\?\./\-_]{4,})",
    re.IGNORECASE,
)


_TDIC_DEFER_RE = re.compile(
    r"link\s+(?:a\s+)?(?:ser[aá]?\s+)?(?:informad[oa]|divulgad[oa])",
    re.IGNORECASE,
)

_ATENDIMENTO_LOCAL_KEYWORDS = (
    "sala ",
    "sala:",
    "bloco",
    "gabinete",
)


def _has_any(text: str, needles: tuple[str, ...]) -> bool:
    norm = _norm(text)
    for n in needles:
        if "*" in n or "." in n:
            if re.search(n, norm):
                return True
        elif n in norm:
            return True
    return False


def _atendimento_window(metodologia_text: str) -> str:
    norm = _norm(metodologia_text)
    idx = norm.find("atendimento")
    if idx < 0:
        return ""

    window_end = idx + 600

    for marker in ("plataformas", "informacoes gerais", "direitos autorais",
                   "6.3", "6.4", "6.5"):
        pos = norm.find(marker, idx + len("atendimento"))
        if pos > 0 and pos < window_end:
            window_end = pos
            break
    return metodologia_text[idx:window_end]


def _check_metodologia(metodologia_text: str) -> list[str]:
    if not metodologia_text or len(metodologia_text.strip()) < 50:
        return []

    findings: list[str] = []


    if _has_any(metodologia_text, _PANDEMIA_PATTERNS):
        findings.append(
            "referências a protocolos de pandemia/biossegurança ainda presentes "
            "— conferir se são aplicáveis ao período do plano"
        )


    has_platform = _has_any(metodologia_text, _TDIC_PLATFORMS)
    has_url = bool(_TDIC_URL_RE.search(metodologia_text))
    has_code = bool(_TDIC_CODE_RE.search(metodologia_text))
    defers_link = bool(_TDIC_DEFER_RE.search(metodologia_text))
    if has_platform and (not (has_url or has_code) or defers_link):
        findings.append(
            "plataforma digital (ex.: Teams/Moodle) mencionada sem URL de "
            "acesso explícita, chave de inscrição ou código da equipe "
            "(ex.: 'link a ser informado na primeira aula' é insuficiente)"
        )


    atend_text = _atendimento_window(metodologia_text)
    if atend_text:
        has_local = _has_any(atend_text, _ATENDIMENTO_LOCAL_KEYWORDS)
        if not has_local:
            findings.append(
                "atendimento ao discente mencionado sem informar a "
                "localização (sala/bloco/gabinete) no mesmo trecho"
            )

    return findings


_BROKEN_URL_RE = re.compile(


    r"\bhps?://|"
    r"\bhtps?://(?!\w)|"
    r"\bhttps?\s+s?://|"
    r"\bh[\u0166\u01a9Ʃ]{1,2}p?s?://|"
    r"minhabiblio\s+teca|"
    r"gatewa\s+y",
    re.IGNORECASE,
)


_EMPTY_DISPONIVEL_RE = re.compile(
    r"Dispon[íi]vel\s+em:\s*(?!\s*https?://)",
    re.IGNORECASE,
)


_AUTHOR_LINE_PREFIX = re.compile(
    r"^[A-ZÀ-Ý][A-ZÀ-Ýa-zà-ý\-' ]+,"
)
_CAP_LINE_PREFIX = re.compile(r"^[A-ZÀ-Ý]")


def _biblio_has_no_bold_titles(biblio_text: str) -> bool:
    lines = [l.strip() for l in biblio_text.splitlines() if l.strip()]
    author_starts = sum(1 for l in lines if _AUTHOR_LINE_PREFIX.match(l))
    if author_starts < 3:

        return False
    cap_starts = sum(1 for l in lines if _CAP_LINE_PREFIX.match(l))
    non_author_cap = cap_starts - author_starts
    return (non_author_cap / author_starts) < 0.9


_AVAL_DETAILED_RECUP_RE = re.compile(
    r"recupera[cç][aã]o\s+de\s+aprendizagem|"
    r"substitutiv[ao]|substituir[aá]|"
    r"segunda\s+chamada|"
    r"fora\s+de\s+[eé]poca|"
    r"\batividade\s+de\s+recupera[cç][aã]o|"
    r"\bARA\b",
    re.IGNORECASE,
)


def _check_avaliacao(aval_text: str) -> list[str]:
    if not aval_text or len(aval_text.strip()) < 50:
        return []
    findings: list[str] = []
    negated = re.search(r"n[ãa]o\s+(?:haver[áa]|ser[áa]|oferec\w*|ter[áa]).{0,90}recupera", aval_text, re.I)
    recovery = re.search(r"recupera[cç][aã]o\s+de\s+aprendizagem|atividade\s+de\s+recupera[cç][aã]o|\bARA\b", aval_text, re.I)
    if negated:
        findings.append("o plano declara que não haverá recuperação — conferir a regra aplicável")
    elif not recovery:
        findings.append(
            "recuperação de aprendizagem não localizada explicitamente; "
            "segunda chamada/substitutiva não provam equivalência. "
            "Conferir o texto integral e a norma aplicável antes do veredito"
        )
    return findings


def _check_bibliografia(biblio_plano: str) -> list[str]:
    if not biblio_plano:
        return []

    findings: list[str] = []


    matches = _BROKEN_URL_RE.findall(biblio_plano)
    if matches:
        findings.append(
            f"{len(matches)} URL(s) da bibliografia com formato quebrado "
            "(protocolo malformado ou quebra em nova linha) — "
            "orientação do curso pede URLs acessíveis"
        )


    empty_disp = _EMPTY_DISPONIVEL_RE.findall(biblio_plano)
    if len(empty_disp) >= 2:
        findings.append(
            f"{len(empty_disp)} entrada(s) 'Disponível em:' sem URL "
            "correspondente — link para e-book omitido ou quebrado"
        )

    return findings


_SEI_OUTDATED_RE = re.compile(
    r"(?:CONGRAD|CONSUN)\s*n?[º°o]?\s*73\s*/?\s*2022|"
    r"calend[áa]rios?\s+acad[êe]micos?\s+para\s+202[0-3]/[12]",
    re.IGNORECASE,
)


def _check_identificacao(ident_text: str, semester: Optional[str] = None) -> list[str]:
    if not ident_text:
        return []
    findings: list[str] = []


    if semester == "2024/2" and _SEI_OUTDATED_RE.search(ident_text):
        findings.append(
            "referência normativa/calendário desatualizados (plano 2024/2 "
            "cita CONGRAD 73/2022, que regula apenas 2022/1-2023/2) — "
            "conferir o calendário aplicável nas orientações fornecidas"
        )
    return findings


_ALL_CHECKS = ("identificacao", "metodologia", "avaliacao", "bibliografia")


def compute_section_signals(
    plan_sections: dict[str, str],
    ficha_sections: Optional[dict[str, str]] = None,
    *,
    enabled_checks: Optional[Iterable[str]] = None,
    semester: Optional[str] = None,
) -> dict[str, list[str]]:
    enabled = set(enabled_checks) if enabled_checks is not None else set(_ALL_CHECKS)
    signals: dict[str, list[str]] = {}

    if "identificacao" in enabled:
        ident = plan_sections.get("identificacao") or ""
        ident_findings = _check_identificacao(ident, semester)
        if ident_findings:
            signals["identificacao"] = ident_findings

    if "metodologia" in enabled:
        met = plan_sections.get("metodologia") or ""
        met_findings = _check_metodologia(met)
        if met_findings:
            signals["metodologia"] = met_findings

    if "avaliacao" in enabled:
        aval = plan_sections.get("avaliacao") or ""
        aval_findings = _check_avaliacao(aval)
        if aval_findings:
            signals["avaliacao"] = aval_findings

    return signals


def compute_extraction_signals(plan_sections: dict[str, str]) -> list[str]:
    return ["Conferir no PDF original (possível perda na extração): " + finding
            for finding in _check_bibliografia(plan_sections.get("bibliografia", ""))]


_DISPLAY = {
    "identificacao": "Identificação",
    "ementa": "Ementa",
    "justificativa": "Justificativa",
    "objetivos": "Objetivos",
    "programa": "Programa",
    "metodologia": "Metodologia",
    "avaliacao": "Avaliação",
    "bibliografia": "Bibliografia",
}


def render_signals_block(signals: dict[str, list[str]]) -> Optional[str]:
    if not signals:
        return None
    lines = [
        "CHECAGENS DETERMINÍSTICAS (pré-processamento — evidência objetiva):",
        "Cada item abaixo é resultado de verificação automática (regex/",
        "heurística) sobre o texto extraído do plano. São pistas concretas",
        "de pontos onde o plano pode estar incompleto ou desatualizado.",
        "Considere essas evidências no seu raciocínio sobre cada seção,",
        "junto com o conteúdo da ficha e das orientações. Você ainda",
        "decide o veredito final — se o item listado não procede ou já",
        "está coberto em outro trecho do plano, pondere e explique.",
        "",
    ]
    for canonical in ("identificacao", "ementa", "justificativa", "objetivos",
                      "programa", "metodologia", "avaliacao", "bibliografia"):
        findings = signals.get(canonical)
        if not findings:
            continue
        display = _DISPLAY.get(canonical, canonical.capitalize())
        lines.append(f"- **{display}** — evidências detectadas:")
        for f in findings:
            lines.append(f"    · {f}")
    return "\n".join(lines)


__all__ = [
    "compute_section_signals",
    "render_signals_block",
]
