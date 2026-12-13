import json

from utils.run_manifest import catalogo_sha256, config_efetiva

CONFIG = {
    "server": {"admin_token": "segredo"},
    "providers": {"default": "openai", "items": {"openai": {"api_key": "sk-x", "default_model": "gpt-5.4-nano"}}},
    "database": {"password": "segredo"},
    "matcher": {"max_min_distance": 0.35, "margin": 0.02},
    "verificacao": {"modelo_extracao": "gpt-5.4-mini-2026-03-17"},
    "agent": {"temperature": 0, "top_p": 0.9, "max_tokens": 4096, "system_prompt": "longo"},
}


def test_config_efetiva_traz_os_valores_e_nenhum_segredo():
    efetiva = config_efetiva(CONFIG)
    texto = json.dumps(efetiva)
    assert "sk-x" not in texto and "segredo" not in texto
    assert efetiva["providers"]["default_models"]["openai"] == "gpt-5.4-nano"
    assert efetiva["matcher"]["max_min_distance"] == 0.35
    assert efetiva["verificacao"]["modelo_extracao"] == "gpt-5.4-mini-2026-03-17"
    assert efetiva["agent"] == {"temperature": 0, "top_p": 0.9, "max_tokens": 4096}


def test_hash_do_catalogo_nao_depende_da_ordem_das_chaves():
    a = [{"codigo": "x", "parametros": {"b": 1, "a": 2}}]
    b = [{"parametros": {"a": 2, "b": 1}, "codigo": "x"}]
    assert catalogo_sha256(a) == catalogo_sha256(b)
    assert catalogo_sha256(a) != catalogo_sha256([{"codigo": "y"}])
