from contextlib import contextmanager

from utils.analyzer import (
    build_analyze_prompt,
    detect_curso_from_plan,
    extract_report_metrics,
    extract_section_verdicts,
    match_ficha_to_plan,
    scan_plan_sections,
    should_use_rag,
)


def test_should_use_rag_smalltalk_false():
    for msg in ["oi", "olá", "tudo bem?", "valeu!", "obrigado", "tchau"]:
        assert should_use_rag(msg) is False, msg


def test_should_use_rag_domain_true():
    assert should_use_rag("analise minha ficha de ementa de BSI") is True
    assert should_use_rag("quais orientações do curso?") is True


def test_should_use_rag_short_non_domain_false():
    assert should_use_rag("hm") is False


def test_should_use_rag_long_non_domain_true():
    assert should_use_rag(
        "preciso que você me explique o raciocínio por trás desse raciocínio longo"
    ) is True


class _FakeCursor:
    def __init__(self, cursos):
        self._cursos = cursos

    def execute(self, *_args, **_kwargs):
        pass

    def fetchall(self):
        return [(c,) for c in self._cursos]


class _FakeDB:
    def __init__(self, cursos):
        self._cursos = cursos

    @contextmanager
    def cursor(self):
        yield _FakeCursor(self._cursos)


def test_detect_curso_word_boundary_prevents_false_match():
    db = _FakeDB(["BSI"])


    assert detect_curso_from_plan(db, "palavra absciso sem relação") is None


def test_detect_curso_direct_match():
    db = _FakeDB(["BSI"])
    assert detect_curso_from_plan(db, "Curso de BSI — plano de ensino") == "BSI"


def test_detect_curso_prefers_longer():
    db = _FakeDB(["BSI", "BSI Noturno"])
    assert detect_curso_from_plan(db, "Plano de BSI Noturno.") == "BSI Noturno"


def test_detect_curso_empty_returns_none():
    db = _FakeDB([])
    assert detect_curso_from_plan(db, "qualquer coisa") is None


class _FakeFichasRepo:
    def __init__(self, hits):
        self._hits = hits

    def search(self, _query, n_results=20):
        return self._hits


def test_match_ficha_returns_best_subject():
    hits = [
        {"subject": "Algoritmos", "distance": 0.2},
        {"subject": "Algoritmos", "distance": 0.25},
        {"subject": "Algoritmos", "distance": 0.3},
        {"subject": "Banco de Dados", "distance": 0.5},
    ]
    res = match_ficha_to_plan(_FakeFichasRepo(hits), "texto do plano")
    assert res is not None
    assert res["subject"] == "Algoritmos"
    assert res["hits"] == 3


def test_match_ficha_rejects_above_threshold():
    hits = [
        {"subject": "X", "distance": 0.9},
        {"subject": "X", "distance": 0.95},
    ]
    assert match_ficha_to_plan(_FakeFichasRepo(hits), "texto") is None


def test_match_ficha_requires_min_hits():
    hits = [{"subject": "Solo", "distance": 0.1}]
    assert match_ficha_to_plan(_FakeFichasRepo(hits), "texto") is None


def test_match_ficha_empty_plan_returns_none():
    assert match_ficha_to_plan(_FakeFichasRepo([]), "") is None


def test_build_analyze_prompt_preserves_huge_plan():
    plan = "x" * 50000
    prompt = build_analyze_prompt(
        plan_text=plan,
        subject="Algoritmos",
        ficha_text="ficha",
        ficha_source="teste.pdf",
        orient_blocks=[],
        plan_max_chars=1000,
    )
    assert plan in prompt
    assert "truncado em 1000" not in prompt
    assert "Algoritmos" in prompt
    assert "PLANO DE ENSINO" in prompt


def test_build_analyze_prompt_without_orientacoes():
    prompt = build_analyze_prompt(
        plan_text="plano",
        subject="X",
        ficha_text="ficha",
        ficha_source="s.pdf",
        orient_blocks=[],
        paired=False,
    )
    assert "Nenhuma orientação relevante" in prompt


def test_build_analyze_prompt_paired_sections_emit_labels():
    body = "x" * 120
    ficha = (
        f"1. EMENTA\n{body}\n\n"
        f"2. OBJETIVOS\n{body}\n\n"
        f"3. BIBLIOGRAFIA\n{body}\n"
    )
    plano = (
        f"1. EMENTA\nconteudo do plano {body}\n\n"
        f"2. OBJETIVOS\nconteudo do plano {body}\n\n"
        f"3. METODOLOGIA\nconteudo do plano {body}\n"
    )
    prompt = build_analyze_prompt(
        plan_text=plano,
        subject="Algoritmos",
        ficha_text=ficha,
        ficha_source="teste.pdf",
        orient_blocks=[],
        paired=True,
    )
    assert "COMPARAÇÃO PAREADA" in prompt
    assert "### Ementa" in prompt
    assert "### Objetivos" in prompt
    assert "[FICHA]" in prompt and "[PLANO]" in prompt

    assert "### Bibliografia" in prompt

    assert "### Metodologia" in prompt


def test_build_analyze_prompt_paired_falls_back_when_no_structure():
    prompt = build_analyze_prompt(
        plan_text="texto corrido sem cabeçalhos reconhecíveis.",
        subject="X",
        ficha_text="outra coisa corrida.",
        ficha_source="s.pdf",
        orient_blocks=[],
        paired=True,
    )
    assert "COMPARAÇÃO PAREADA" not in prompt
    assert "PLANO DE ENSINO" in prompt
    assert "FICHA DA DISCIPLINA" in prompt


def test_extract_report_metrics_counts_bullets():
    md = (
        "## Resumo Executivo\n"
        "Aprovado.\n\n"
        "## Conformidades\n"
        "- item 1\n"
        "- item 2\n"
        "- item 3\n\n"
        "## Desconformidades\n"
        "Nenhuma desconformidade encontrada.\n\n"
        "## Itens Obrigatórios Faltantes\n"
        "- faltante A\n"
        "1. faltante B\n"
    )
    metrics = extract_report_metrics(md)
    assert metrics["conformidades"] == 3
    assert metrics["desconformidades"] == 0
    assert metrics["faltantes"] == 2
    assert metrics["total_chars"] == len(md)


def test_extract_report_metrics_empty_returns_empty():
    assert extract_report_metrics("") == {}


def test_scan_plan_sections_empty_plan():
    scan = scan_plan_sections("")
    assert scan["total_chars"] == 0
    assert scan["present"] == []
    assert "bibliografia" in scan["missing"]
    assert "ementa" in scan["missing"]


def test_scan_plan_sections_headers_only_are_empty():
    plan = (
        "1. EMENTA\n\n"
        "2. OBJETIVOS\n\n"
        "3. PROGRAMA\n\n"
        "4. METODOLOGIA\n\n"
        "5. AVALIAÇÃO\n\n"
        "6. BIBLIOGRAFIA\n\n"
    )
    scan = scan_plan_sections(plan, min_body_chars=30)

    assert set(scan["empty"]).issuperset(
        {"ementa", "objetivos", "programa", "metodologia", "avaliacao"}
    )


def test_scan_plan_sections_full_plan_marks_present():
    body = "x" * 200
    plan = (
        f"1. EMENTA\n{body}\n\n"
        f"2. JUSTIFICATIVA\n{body}\n\n"
        f"3. OBJETIVOS\n{body}\n\n"
        f"4. PROGRAMA\n{body}\n\n"
        f"5. METODOLOGIA\n{body}\n\n"
        f"6. AVALIAÇÃO\n{body}\n\n"
        f"7. BIBLIOGRAFIA\n{body}\n\n"
    )
    scan = scan_plan_sections(plan, min_body_chars=30)
    expected = {"ementa", "justificativa", "objetivos", "programa",
                "metodologia", "avaliacao", "bibliografia"}
    assert expected.issubset(set(scan["present"]))
    assert scan["missing"] == [] or set(scan["missing"]).isdisjoint(expected)


def test_extract_section_verdicts_canonical_labels():
    md = (
        "- **Identificação:** De acordo — dados consistentes.\n"
        "- **Ementa:** Parcialmente de acordo — falta tópico X.\n"
        "- **Objetivos:** Não está de acordo — ausente no plano.\n"
        "- **Bibliografia Básica:** De acordo — completa.\n"
    )
    verdicts = extract_section_verdicts(md)
    assert verdicts["identificacao"]["label"] == "de_acordo"
    assert verdicts["ementa"]["label"] == "parcialmente"
    assert verdicts["objetivos"]["label"] == "nao_conforme"
    assert verdicts["bibliografia"]["label"] == "de_acordo"
    assert "falta tópico X" in verdicts["ementa"]["justification"]


def test_extract_section_verdicts_ok_nao_ok():
    md = (
        "- **Ementa:** OK — copiada da ficha.\n"
        "- **Programa:** Não OK — faltam tópicos.\n"
        "- **Objetivos:** Nao ok — ausente.\n"
    )
    verdicts = extract_section_verdicts(md)
    assert verdicts["ementa"]["label"] == "de_acordo"
    assert verdicts["programa"]["label"] == "nao_conforme"
    assert verdicts["objetivos"]["label"] == "nao_conforme"


def test_extract_section_verdicts_accepts_plain_format():
    md = (
        "- Ementa: De acordo — ok\n"
        "- Programa: Não conforme — faltam tópicos\n"
    )
    verdicts = extract_section_verdicts(md)
    assert verdicts["ementa"]["label"] == "de_acordo"
    assert verdicts["programa"]["label"] == "nao_conforme"


def test_extract_section_verdicts_empty_returns_empty():
    assert extract_section_verdicts("") == {}


def test_extract_report_metrics_includes_verdicts_block():
    md = (
        "## Resumo Executivo\nOK\n\n"
        "## Vereditos por Seção\n"
        "- **Ementa:** De acordo — ok\n"
        "- **Bibliografia:** Não está de acordo — ausente\n"
    )
    metrics = extract_report_metrics(md)
    assert "verdicts" in metrics
    assert metrics["verdicts"]["ementa"]["label"] == "de_acordo"
    assert metrics["verdicts"]["bibliografia"]["label"] == "nao_conforme"
