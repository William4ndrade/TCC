import json
from types import SimpleNamespace

import pytest

from providers.base import ProviderError
from providers.openai_compat import XAIProvider
from providers.registry import DEFAULT_PROVIDER_SETTINGS, build_registry_from_config
from verificacao.extracao import SCHEMA_EXTRACAO, SYSTEM_EXTRACAO


class _Completions:
    def __init__(self, respostas):
        self.respostas, self.chamadas = list(respostas), []

    def create(self, **kwargs):
        self.chamadas.append(kwargs)
        r = self.respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _resposta(conteudo, finish="stop"):
    usage = SimpleNamespace(model_dump=lambda: {"prompt_tokens": 1200, "completion_tokens": 300,
                                                "total_tokens": 1500})
    msg = SimpleNamespace(content=conteudo, refusal=None)
    return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason=finish)], usage=usage,
                           model="grok-4.7-0901", system_fingerprint="fp_x")


def _provider(respostas, **kw):
    p = XAIProvider(api_key="xai-chave-de-teste-123456", base_url="https://api.x.ai/v1",
                    default_model="grok-4.7", **kw)
    comp = _Completions(respostas)
    p._client = SimpleNamespace(chat=SimpleNamespace(completions=comp))
    return p, comp


def test_xai_envia_json_schema_estrito_e_registra_uso():
    p, comp = _provider([_resposta(json.dumps({"docente": {"nome": "X", "trecho": "X"}}))])
    r = p.analyze("plano", schema=SCHEMA_EXTRACAO, system_prompt=SYSTEM_EXTRACAO, temperature=0,
                  max_tokens=12000)
    chamada = comp.chamadas[0]
    assert chamada["model"] == "grok-4.7"
    assert chamada["response_format"]["type"] == "json_schema"
    assert chamada["response_format"]["json_schema"]["strict"] is True
    assert chamada["response_format"]["json_schema"]["schema"] is SCHEMA_EXTRACAO

    assert chamada["max_tokens"] == 12000 and "max_completion_tokens" not in chamada
    assert chamada["temperature"] == 0
    assert r.usage["prompt_tokens"] == 1200
    assert r.sent_parameters["response_format"] == "json_schema"
    assert r.sent_parameters["resolved_model"] == "grok-4.7-0901"


def test_xai_capacidades():
    p, _ = _provider([])
    caps = p.capabilities()
    assert caps["structured_output"] and caps["usage"] and not caps["pdf_input"]


def test_xai_resposta_truncada_vira_erro():
    p, _ = _provider([_resposta("{", finish="length")])
    with pytest.raises(ProviderError, match="length"):
        p.analyze("plano", schema=SCHEMA_EXTRACAO)


def test_xai_erro_de_auth_traz_status_e_mensagem_sem_chave():
    class AuthenticationError(Exception):
        status_code = 401
        message = "Incorrect API key provided: xai-chave-de-teste-123456"
    p, _ = _provider([AuthenticationError()])
    with pytest.raises(ProviderError) as exc:
        p.analyze("plano", schema=SCHEMA_EXTRACAO)
    texto = str(exc.value)
    assert "HTTP 401" in texto and "Incorrect API key" in texto
    assert "xai-chave-de-teste-123456" not in texto


def test_registry_xai_usa_env_quando_config_vazia_ou_placeholder(monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", "xai-do-ambiente-999999")
    for valor in ("", "YOUR_XAI_API_KEY_HERE", None):
        item = {"enabled": True} if valor is None else {"enabled": True, "api_key": valor}
        reg = build_registry_from_config({"providers": {"default": "xai", "items": {"xai": item}}})
        p = reg.get("xai")
        assert p.api_key == "xai-do-ambiente-999999"
        assert p.base_url == "https://api.x.ai/v1"
        assert p.default_model == DEFAULT_PROVIDER_SETTINGS["xai"]["default_model"] == "grok-4.7"


def test_registry_xai_chave_do_config_tem_prioridade(monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", "xai-do-ambiente-999999")
    reg = build_registry_from_config({"providers": {"default": "xai", "items": {
        "xai": {"enabled": True, "api_key": "xai-do-config-111111", "default_model": "grok-4.3"}}}})
    assert reg.get("xai").api_key == "xai-do-config-111111"
    assert reg.get("xai").default_model == "grok-4.3"


def test_registry_troca_modelo_aposentado(monkeypatch):
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    reg = build_registry_from_config({"providers": {"default": "xai", "items": {
        "xai": {"enabled": True, "default_model": "grok-2-latest"}}}})
    assert reg.get("xai").default_model == "grok-4.7"
    assert not reg.get("xai").is_configured()
