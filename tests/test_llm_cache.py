from db.llm_cache import cache_key


BASE = dict(provider="openai", model="gpt-5.4-mini", system_prompt="sys",
            prompt="analise isto", schema={"type": "object"})


def test_mesma_entrada_mesma_chave():
    assert cache_key(**BASE) == cache_key(**BASE)


def test_chave_muda_com_o_modelo():
    assert cache_key(**BASE) != cache_key(**{**BASE, "model": "gpt-5.4-nano"})


def test_chave_muda_com_o_system_prompt():
    assert cache_key(**BASE) != cache_key(**{**BASE, "system_prompt": "outro"})


def test_chave_muda_com_o_schema():


    outro = {**BASE, "schema": {"type": "object", "properties": {"x": {"enum": ["a"]}}}}
    assert cache_key(**BASE) != cache_key(**outro)


def test_chave_muda_com_o_documento_no_modo_multimodal():

    a = cache_key(**BASE, mode="multimodal", document_sha256="aaa")
    b = cache_key(**BASE, mode="multimodal", document_sha256="bbb")
    assert a != b


def test_chave_muda_com_o_modo():
    assert cache_key(**BASE, mode="text") != cache_key(**BASE, mode="multimodal")
