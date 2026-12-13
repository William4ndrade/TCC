import json

import pytest

from utils.analysis_result import parse_model_json
from providers.openai_compat import _formato_nao_suportado


OBJETO = {"sections": {"ementa": {"label": "de_acordo"}}}


def test_json_puro():
    assert parse_model_json(json.dumps(OBJETO)) == OBJETO


def test_dict_passa_direto():
    assert parse_model_json(OBJETO) == OBJETO


def test_cerca_de_codigo_com_rotulo():

    bruto = "```json\n" + json.dumps(OBJETO) + "\n```"
    assert parse_model_json(bruto) == OBJETO


def test_cerca_de_codigo_sem_rotulo():
    assert parse_model_json("```\n" + json.dumps(OBJETO) + "\n```") == OBJETO


def test_frase_antes_e_depois():
    bruto = "Claro! Aqui está a análise:\n" + json.dumps(OBJETO) + "\nEspero ter ajudado."
    assert parse_model_json(bruto) == OBJETO


def test_chaves_aninhadas_nao_param_no_primeiro_fechamento():
    aninhado = {"sections": {"ementa": {"plan_evidence": [{"quote": "x"}]}}}
    bruto = "Resposta:\n" + json.dumps(aninhado) + "\n"
    assert parse_model_json(bruto) == aninhado


def test_chave_dentro_de_string_nao_confunde_a_contagem():


    com_chaves = {"sections": {"ementa": {"justification": 'usa {chave} e \\"aspas\\"'}}}
    bruto = "texto antes " + json.dumps(com_chaves)
    assert parse_model_json(bruto) == com_chaves


def test_resposta_vazia_e_erro_explicito():
    with pytest.raises(ValueError, match="vazia"):
        parse_model_json("   ")


def test_sem_json_nenhum_e_erro_explicito():
    with pytest.raises(ValueError, match="extrair JSON"):
        parse_model_json("Desculpe, não consigo analisar este documento.")


@pytest.mark.parametrize("mensagem", [
    "Invalid value for 'response_format'",
    "json_schema is not supported by this model",
    "Unrecognized request argument supplied: response_format",
    "This endpoint does not support structured outputs",
])
def test_reconhece_recusa_de_formato(mensagem):
    assert _formato_nao_suportado(Exception(mensagem))


@pytest.mark.parametrize("mensagem", [
    "Connection error", "Read timed out", "model not found",
])
def test_nao_confunde_falha_de_infra_com_recusa_de_formato(mensagem):
    assert not _formato_nao_suportado(Exception(mensagem))


def test_status_de_infra_nunca_degrada():


    for status in (401, 403, 429, 500, 503):
        exc = Exception("invalid_request_error unsupported")
        exc.status_code = status
        assert not _formato_nao_suportado(exc)
