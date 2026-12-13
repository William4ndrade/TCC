from __future__ import annotations

import re
from typing import Optional


_NUM_H_RE = r"(\d{1,4})\s*(?:h(?:oras?|s)?|:)"


_TOTAL_RE = re.compile(
    r"(?:carga\s+hor[áa]ria\s+total|ch\s+total|total\s+de\s+(?:horas|carga))"
    r"[^\d\n]{0,30}(\d{1,4})",
    re.IGNORECASE,
)
_TOTAL_GENERIC_RE = re.compile(
    r"(?:carga\s+hor[áa]ria|ch)\s*[:\-]?\s*(\d{1,4})\s*h",
    re.IGNORECASE,
)


_WEEKLY_RE = re.compile(
    r"(?:ch\s+semanal|carga\s+hor[áa]ria\s+semanal|horas?\s+semanais?)"
    r"[^\d\n]{0,20}(\d{1,3})",
    re.IGNORECASE,
)
_WEEKLY_INLINE_RE = re.compile(
    r"(\d{1,3})\s*h(?:oras?)?\s+semanais?",
    re.IGNORECASE,
)


_AAE_RE = re.compile(
    r"(?:a\.?a\.?e\.?|atividades?\s+(?:acad[êe]micas?\s+)?(?:espec[íi]ficas?|"
    r"complementares?|extra(?:classes?)?|extra[\s\-]?classe))"
    r"[^\d\n]{0,30}(\d{1,3})",
    re.IGNORECASE,
)


_WEEKS_RE = re.compile(
    r"(\d{1,2})\s*semanas?\s+letivas?",
    re.IGNORECASE,
)


def _first_int(regex: re.Pattern, text: str) -> Optional[int]:
    m = regex.search(text)
    if not m:
        return None
    try:
        return int(m.group(1))
    except (ValueError, IndexError):
        return None


def parse_carga_horaria(text: str) -> dict:
    if not text:
        return {}

    total = _first_int(_TOTAL_RE, text) or _first_int(_TOTAL_GENERIC_RE, text)
    weekly = _first_int(_WEEKLY_RE, text) or _first_int(_WEEKLY_INLINE_RE, text)
    aae = _first_int(_AAE_RE, text)
    weeks = _first_int(_WEEKS_RE, text)

    parsed: dict = {}
    if total is not None:
        parsed["total"] = total
    if weekly is not None:
        parsed["weekly"] = weekly
    if aae is not None:
        parsed["aae"] = aae
    if weeks is not None:
        parsed["weeks"] = weeks
    return parsed


def check_carga_horaria(
    text: str,
    *,
    expected_total: Optional[int] = None,
    expected_weeks: int = 15,
    expected_weekly: Optional[int] = None,
    min_aae: int = 0,
    tolerance: int = 2,
) -> Optional[str]:
    parsed = parse_carga_horaria(text)
    if not parsed and not (expected_total or min_aae):
        return None

    lines: list[str] = []
    lines.append("## Sinal determinístico — Carga Horária")

    if parsed:
        observed_parts = []
        if "total" in parsed:
            observed_parts.append(f"total declarada: {parsed['total']}h")
        if "weekly" in parsed:
            observed_parts.append(f"semanal declarada: {parsed['weekly']}h")
        if "weeks" in parsed:
            observed_parts.append(f"semanas letivas declaradas: {parsed['weeks']}")
        if "aae" in parsed:
            observed_parts.append(f"AAE declarada: {parsed['aae']}h")
        lines.append("Observado no plano: " + "; ".join(observed_parts) + ".")
    else:
        lines.append("Observado no plano: nenhum valor numérico de carga horária encontrado.")


    derived_total = expected_total
    if derived_total is None and expected_weekly is not None:
        derived_total = expected_weeks * expected_weekly


    findings: list[str] = []

    if derived_total is not None and "total" in parsed:
        diff = abs(parsed["total"] - derived_total)
        if diff > tolerance:
            findings.append(
                f"Divergência: total declarado ({parsed['total']}h) diverge do esperado "
                f"({derived_total}h = {expected_weeks} semanas × "
                f"{expected_weekly or '?'}h/semana) em {diff}h."
            )

    if expected_weekly is not None and "weekly" in parsed:
        if parsed["weekly"] != expected_weekly:
            findings.append(
                f"Divergência: CH semanal declarada ({parsed['weekly']}h) difere da "
                f"esperada ({expected_weekly}h)."
            )

    if "weekly" in parsed and "total" in parsed:
        implied_weeks = parsed["total"] / max(parsed["weekly"], 1)
        if abs(implied_weeks - expected_weeks) > 1:
            findings.append(
                f"Inconsistência interna: total ({parsed['total']}h) ÷ semanal "
                f"({parsed['weekly']}h) = {implied_weeks:.1f} semanas, mas o padrão "
                f"é {expected_weeks} semanas letivas."
            )

    if min_aae > 0:
        if "aae" not in parsed:
            findings.append(
                f"AAE não declarada no plano (mínimo esperado: {min_aae}h)."
            )
        elif parsed["aae"] < min_aae:
            findings.append(
                f"AAE insuficiente: {parsed['aae']}h declarada, mínimo {min_aae}h."
            )

    if not findings:
        lines.append(
            "Nenhuma divergência aritmética detectada — use este sinal apenas "
            "como confirmação, não repita a conta."
        )
    else:
        lines.append("Divergências detectadas (trate como fato, não re-calcule):")
        for f in findings:
            lines.append(f"- {f}")
        lines.append(
            "No veredito da seção 'Identificação' (ou seção equivalente que "
            "trate de carga horária), reflita essas divergências — não as ignore."
        )

    return "\n".join(lines)


__all__ = ["parse_carga_horaria", "check_carga_horaria"]
