from __future__ import annotations

import re
from datetime import date, timedelta

_MESES = {"janeiro": 1, "fevereiro": 2, "marco": 3, "março": 3, "abril": 4, "maio": 5,
          "junho": 6, "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10,
          "novembro": 11, "dezembro": 12}

DIAS = ("segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo")


def parse_data(texto: str, *, ano_padrao: int | None = None) -> date | None:
    texto = (texto or "").strip().lower()
    m = re.fullmatch(r"(\d{1,2})\s*/\s*(\d{1,2})(?:\s*/\s*(\d{2,4}))?", texto)
    if m:
        dia, mes, ano = int(m.group(1)), int(m.group(2)), m.group(3)
        ano = int(ano) if ano else ano_padrao
        if ano is None:
            return None
        ano = ano + 2000 if ano < 100 else ano
    else:
        m = re.fullmatch(r"(\d{1,2})\s+de\s+([a-zç]+)\s+de\s+(\d{4})", texto)
        if not m or m.group(2) not in _MESES:
            return None
        dia, mes, ano = int(m.group(1)), _MESES[m.group(2)], int(m.group(3))
    try:
        return date(ano, mes, dia)
    except ValueError:
        return None


class Calendario:
    def __init__(self, periodos: list[list[str]], feriados: list[str]):
        self.periodos = [(parse_data(a), parse_data(b)) for a, b in periodos]
        if any(a is None or b is None or a > b for a, b in self.periodos):
            raise ValueError("Período letivo inválido no cadastro")
        self.feriados = {d for d in (parse_data(f) for f in feriados) if d}

    @property
    def inicio(self) -> date:
        return min(a for a, _ in self.periodos)

    @property
    def fim(self) -> date:
        return max(b for _, b in self.periodos)

    def letivo(self, dia: date) -> bool:
        return any(a <= dia <= b for a, b in self.periodos) and dia not in self.feriados

    def aulas_por_dia_semana(self) -> dict[str, int]:
        contagem = dict.fromkeys(DIAS, 0)
        for a, b in self.periodos:
            dia = a
            while dia <= b:
                if dia not in self.feriados:
                    contagem[DIAS[dia.weekday()]] += 1
                dia += timedelta(days=1)
        return contagem

    def ano_de(self, dia: int, mes: int) -> int | None:
        for a, b in self.periodos:
            for ano in {a.year, b.year}:
                try:
                    candidato = date(ano, mes, dia)
                except ValueError:
                    continue
                if a <= candidato <= b:
                    return ano
        return None
