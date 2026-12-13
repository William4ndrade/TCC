import threading

import pytest

from embeddings.service import EmbeddingService


class _TokenizerCiumento:

    def __init__(self):
        self.em_uso = False
        self.violacoes = 0

    def __call__(self, text, **kwargs):
        if self.em_uso:
            self.violacoes += 1
            raise RuntimeError("Already borrowed")
        self.em_uso = True
        try:

            threading.Event().wait(0.002)
            return {"offset_mapping": [(i, i + 1) for i in range(len(text))]}
        finally:
            self.em_uso = False

    def num_special_tokens_to_add(self, pair):
        return 2


class _ModeloFalso:
    max_seq_length = 128

    def __init__(self):
        self.tokenizer = _TokenizerCiumento()

    def encode(self, textos, **kwargs):
        import numpy as np
        return np.ones((len(textos), 384), dtype="float32")


@pytest.fixture
def servico():
    service = EmbeddingService(model_name="fake", dimension=384)
    service._model = _ModeloFalso()
    return service


def test_embed_batch_concorrente_nao_quebra_o_tokenizer(servico):
    erros = []

    def trabalha():
        try:
            servico.embed_batch(["texto de teste para o encoder " * 3])
        except Exception as exc:
            erros.append(exc)

    threads = [threading.Thread(target=trabalha) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert erros == []
    assert servico._model.tokenizer.violacoes == 0


def test_split_text_concorrente_nao_quebra_o_tokenizer(servico):
    erros = []

    def trabalha():
        try:
            servico.split_text("outro texto qualquer " * 5)
        except Exception as exc:
            erros.append(exc)

    threads = [threading.Thread(target=trabalha) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert erros == []
    assert servico._model.tokenizer.violacoes == 0
