import json
from types import SimpleNamespace
from copy import deepcopy

import pytest

from scripts.benchmark import compare
from utils.analyzer import build_analyze_prompt, extract_section_verdicts
from utils.analysis_result import SECTIONS, validate_result, render_result
from utils.det_signals import compute_section_signals, compute_extraction_signals
from utils.requirements import applicable_requirements, validate_requirement
from providers.base import ProviderError
from providers.openai_compat import OpenAICompatibleProvider


def result_fixture():
    return {"sections": {s: {
        "label": "de_acordo", "justification": "Regra atendida", "requirement_ids": [],
        "plan_evidence": [{"source_id": "plano", "quote": "Atividade presencial", "page": 1, "modality": "text"}],
        "rule_evidence": [{"source_id": "ficha", "quote": "Deve ter atividade presencial", "page": None, "modality": "text"}],
        "suggestion": "",
    } for s in SECTIONS}}


@pytest.fixture
def sources():
    return {
        "plano": {"kind": "plan", "text": "Atividade presencial", "pages": {"1": "Atividade presencial"}},
        "ficha": {"kind": "rule", "text": "Deve ter atividade presencial", "pages": {}},
    }


def test_missing_predictions_keep_denominator_and_reduce_recall():
    r = compare({"D": {"ementa": "de_acordo", "avaliacao": "parcialmente"}},
                {"D": {"ementa": "de_acordo"}})
    assert r["overall"]["accuracy"] == .5
    assert r["overall"]["coverage"] == .5
    assert r["overall"]["conditional_accuracy"] == 1
    assert r["problem_detection"]["recall"] == 0


def test_abstention_is_not_an_academic_rejection_or_discarded():
    r = compare({"D": {"ementa": "de_acordo"}}, {"D": {"ementa": "nao_verificavel"}})
    assert r["overall"]["total"] == r["overall"]["abstained"] == 1
    assert r["overall"]["conditional_accuracy"] is None
    assert r["problem_detection"]["fp"] == 0


def test_unstructured_plan_preserved_with_structured_ficha():
    plan = "Ementa: CONTEUDO_INDISPENSAVEL.\nMetodologia: aulas práticas sem numeração."
    prompt = build_analyze_prompt(plan, "X", "1. EMENTA\nProgramação e algoritmos", "f.pdf", [])
    assert plan in prompt
    assert "[PLANO]\n[SEÇÃO VAZIA/AUSENTE]" not in prompt


def test_end_of_long_sections_and_unclassified_sections_survive():
    plan = "1. EMENTA\n" + "conteúdo " * 1500 + "EVIDENCIA_FINAL\n9. OUTROS\nCONTEUDO_EXTRA"
    prompt = build_analyze_prompt(plan, "X", "1. EMENTA\nRegra", "f.pdf", [], per_section_max_chars=30)
    assert plan in prompt


def test_calendar_scope_is_not_guessed_from_cited_resolution():
    sections = {"identificacao": "Plano 2022/1. CONGRAD 73/2022"}
    assert not compute_section_signals(sections)
    assert not compute_section_signals(sections, semester="2022/1")


def test_negation_does_not_satisfy_recovery_detector():
    signals = compute_section_signals({"avaliacao": "Não haverá recuperação de aprendizagem nesta disciplina. Serão realizadas duas provas regulares."})
    assert any("não haverá" in signal for signal in signals["avaliacao"])


def test_extraction_findings_do_not_become_domain_signals():
    sections = {"bibliografia": "Livro disponível em hps://example.com/livro"}
    assert not compute_section_signals(sections)
    assert compute_extraction_signals(sections)


def test_structured_round_trip(sources):
    result = validate_result(json.dumps(result_fixture()), sources)
    assert result["status"] == "de_acordo"
    assert len(extract_section_verdicts(render_result(result))) == 8


@pytest.mark.parametrize("field,value", [("quote", "CITAÇÃO INVENTADA"), ("source_id", "inexistente")])
def test_fabricated_evidence_requires_review(sources, field, value):
    raw = result_fixture()
    raw["sections"]["ementa"]["plan_evidence"][0][field] = value
    result = validate_result(raw, sources)

    assert result["sections"]["ementa"]["label"] == "nao_verificavel"
    assert result["status"] == "revisao_necessaria"
    assert "CITAÇÃO INVENTADA" not in render_result(result)


def test_wrong_page_keeps_verdict_and_flags_location(sources):


    raw = result_fixture()
    raw["sections"]["ementa"]["plan_evidence"][0]["page"] = 99
    result = validate_result(raw, sources)
    assert result["sections"]["ementa"]["label"] == "de_acordo"
    assert result["sections"]["ementa"]["plan_evidence"][0]["page_verified"] is False
    assert any("não na página 99" in w for w in result["warnings"])
    assert "página não confirmada" in render_result(result)


def test_one_bad_citation_does_not_invalidate_the_whole_section(sources):


    raw = result_fixture()
    good = raw["sections"]["ementa"]["plan_evidence"][0]
    raw["sections"]["ementa"]["plan_evidence"] = [dict(good, quote="INVENTADA"), good]
    result = validate_result(raw, sources)
    assert result["sections"]["ementa"]["label"] == "de_acordo"
    assert len(result["sections"]["ementa"]["plan_evidence"]) == 1
    assert any("descartada" in w for w in result["warnings"])


def test_unknown_requirement_id_is_dropped_without_killing_the_verdict(sources):


    raw = result_fixture()
    raw["sections"]["ementa"]["requirement_ids"] = ["orientacao:abc:74"]
    result = validate_result(raw, sources)
    assert result["sections"]["ementa"]["label"] == "de_acordo"
    assert result["sections"]["ementa"]["requirement_ids"] == []
    assert any("não reconhecidos" in w for w in result["warnings"])


def test_visual_evidence_only_when_page_was_supplied(sources):
    raw = result_fixture()
    raw["sections"]["ementa"]["plan_evidence"][0].update(modality="visual", quote="Tabela visível")
    assert validate_result(raw, sources)["status"] == "revisao_necessaria"
    sources["plano"]["visual_pages"] = [1]
    result = validate_result(raw, sources)
    assert result["sections"]["ementa"]["label"] == "de_acordo"
    assert any("somente a localização" in w for w in result["warnings"])


def test_missing_section_is_invalid_schema(sources):
    raw = result_fixture()
    del raw["sections"]["ementa"]
    with pytest.raises(Exception):
        validate_result(raw, sources)


def test_uncovered_mandatory_requirement_requires_review(sources):
    result = validate_result(result_fixture(), sources, [{"id": "R1", "sections": ["ementa"]}])
    assert result["sections"]["ementa"]["label"] == "nao_verificavel"


def make_provider(create):
    provider = object.__new__(OpenAICompatibleProvider)
    provider.id = "mock"
    provider.default_model = "mock"
    provider.history = []
    provider.options = {}
    provider.usage = {}
    provider._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    return provider


def test_provider_failure_is_not_report_text():
    def fail(**kwargs):
        raise RuntimeError("simulated")
    provider = make_provider(fail)
    with pytest.raises(ProviderError):
        list(provider.chat("teste"))
    assert provider.history == []


def test_truncated_stream_is_failure():
    event = SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=None), finish_reason="length")])
    provider = make_provider(lambda **kwargs: iter([event]))
    with pytest.raises(ProviderError):
        list(provider.chat("teste"))


def test_forks_do_not_share_history():
    provider = make_provider(None)
    a, b = provider.fork(), provider.fork()
    a.history.append({"role": "user", "content": "privado"})
    assert not b.history and not provider.history


def test_new_model_omits_unsupported_sampling_parameters():
    calls = []
    response = SimpleNamespace(choices=[SimpleNamespace(
        finish_reason="stop", message=SimpleNamespace(content='{}', refusal=None))], usage=None)
    def create(**kwargs):
        calls.append(kwargs)
        return response
    provider = make_provider(create)
    provider.id = "openai"
    provider.analyze("p", schema={}, model="gpt-6-astra", temperature=0, top_p=.9)
    assert "max_completion_tokens" in calls[0]
    assert "temperature" not in calls[0] and "top_p" not in calls[0]


def test_requirement_scope_and_unknown_context():
    rows = [{"id": "R1", "course": "BSI", "valid_from": "2024/1", "valid_to": "2024/2"}]
    assert applicable_requirements(rows, {"course": "BSI", "semester": "2022/1"}) == ([], [])
    assert applicable_requirements(rows, {"course": "BSI"}) == ([], rows)
    assert applicable_requirements(rows, {"course": "BSI", "semester": "2024/2"}) == (rows, [])


def test_requirement_quote_must_exist():
    source = {"full_text": "Texto original da resolução"}
    with pytest.raises(ValueError, match="Trecho não localizado"):
        validate_requirement({"quote": "Uma regra inventada que não consta"}, source)


def test_ordem_do_schema_e_a_configuracao_medida():


    from utils.analysis_result import SECTION_SCHEMA
    ordem = list(SECTION_SCHEMA["properties"])
    assert ordem.index("label") < ordem.index("justification")
    assert ordem.index("justification") < ordem.index("plan_evidence")


def test_resultado_carrega_parametros_efetivamente_enviados():


    from providers.base import GenerationResult
    assert GenerationResult("x").sent_parameters == {}
    r = GenerationResult("x", sent_parameters={"model": "gpt-5.4-mini", "max_completion_tokens": 8192})
    assert "temperature" not in r.sent_parameters
    assert r.sent_parameters["model"] == "gpt-5.4-mini"


def test_schema_derivado_fixa_os_ids_permitidos(sources):


    from utils.analysis_result import build_analysis_schema
    reqs = [{"id": "R-BIB", "sections": ["bibliografia"]},
            {"id": "R-MET", "sections": ["metodologia"]}]
    schema = build_analysis_schema(sources, reqs)
    bib = schema["properties"]["sections"]["properties"]["bibliografia"]["properties"]
    assert bib["requirement_ids"]["items"]["enum"] == ["R-BIB"]
    met = schema["properties"]["sections"]["properties"]["metodologia"]["properties"]
    assert met["requirement_ids"]["items"]["enum"] == ["R-MET"]


def test_schema_derivado_separa_fonte_do_plano_da_fonte_normativa(sources):


    from utils.analysis_result import build_analysis_schema
    props = build_analysis_schema(sources, [])["properties"]["sections"]["properties"]["ementa"]["properties"]
    assert props["plan_evidence"]["items"]["properties"]["source_id"]["enum"] == ["plano"]
    assert props["rule_evidence"]["items"]["properties"]["source_id"]["enum"] == ["ficha"]


def test_schema_derivado_sem_requisitos_aceita_string_livre(sources):


    from utils.analysis_result import build_analysis_schema
    props = build_analysis_schema(sources, [])["properties"]["sections"]["properties"]["ementa"]["properties"]
    assert "enum" not in props["requirement_ids"]["items"]


def test_resposta_gerada_sob_schema_derivado_ainda_valida(sources):


    from utils.analysis_result import build_analysis_schema
    build_analysis_schema(sources, [{"id": "R1", "sections": ["ementa"]}])
    raw = result_fixture()
    raw["sections"]["ementa"]["requirement_ids"] = ["R1"]
    result = validate_result(raw, sources, [{"id": "R1", "sections": ["ementa"]}])
    assert result["sections"]["ementa"]["label"] == "de_acordo"


def test_consolidacao_depende_so_do_manifesto(sources):


    import app as aplicacao
    manifest = {"sources": sources, "requirements": [], "warnings": ["aviso"],
                "extraction": {"text": "x", "pages": [{"text": "x"}]},
                "input_mode": "text", "unresolved_requirements": [],
                "motivo_extracao": "extração", "motivo_escopo": "escopo"}
    result = aplicacao.consolidar_resultado(json.dumps(result_fixture()), manifest)
    assert result["status"] == "de_acordo"
    assert "aviso" in result["warnings"]


def test_consolidacao_suspende_por_escopo_nao_resolvido(sources):
    import app as aplicacao
    manifest = {"sources": sources, "requirements": [], "warnings": [],
                "extraction": {"text": "x", "pages": [{"text": "x"}]},
                "input_mode": "text",
                "unresolved_requirements": [{"id": "R1", "sections": ["ementa"]}],
                "motivo_extracao": "extração", "motivo_escopo": "informe o curso"}
    result = aplicacao.consolidar_resultado(json.dumps(result_fixture()), manifest)
    assert result["sections"]["ementa"]["label"] == "nao_verificavel"
    assert result["sections"]["ementa"]["justification"] == "informe o curso"

    assert result["sections"]["programa"]["label"] == "de_acordo"


def test_consolidacao_so_suspende_extracao_acima_do_limiar(sources):

    import app as aplicacao
    base = {"sources": sources, "requirements": [], "warnings": [],
            "input_mode": "text", "unresolved_requirements": [],
            "motivo_extracao": "extração incompleta", "motivo_escopo": "escopo"}
    poucas = {"text": "x", "pages": [{"text": "a"}] * 4 + [{"text": ""}]}
    muitas = {"text": "x", "pages": [{"text": "a"}] + [{"text": ""}] * 4}
    assert aplicacao.consolidar_resultado(
        json.dumps(result_fixture()), {**base, "extraction": poucas}
    )["sections"]["ementa"]["label"] == "de_acordo"
    assert aplicacao.consolidar_resultado(
        json.dumps(result_fixture()), {**base, "extraction": muitas}
    )["sections"]["ementa"]["label"] == "nao_verificavel"


def test_resultado_registra_o_snapshot_que_respondeu():


    class Resposta:
        model = "gpt-5.4-mini-2026-03-17"
        system_fingerprint = "fp_abc123"
        usage = None
        choices = [SimpleNamespace(finish_reason="stop",
                                   message=SimpleNamespace(content='{"sections": {}}', refusal=None))]
    provider = make_provider(lambda **kw: Resposta())
    provider.id = "openai"
    r = provider.analyze("p", schema={"type": "object"}, model="gpt-5.4-mini")
    assert r.sent_parameters["model"] == "gpt-5.4-mini"
    assert r.sent_parameters["resolved_model"] == "gpt-5.4-mini-2026-03-17"
    assert r.sent_parameters["system_fingerprint"] == "fp_abc123"
