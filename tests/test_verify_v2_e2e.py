import hashlib
import io
import json
from pathlib import Path

import pytest

from providers.base import GenerationResult
from tests.test_app_integration import application

RAIZ = Path(__file__).resolve().parents[1]
D24 = RAIZ / "data/BSI_MC_2024_2"
PLANO = D24 / "preliminares/BSIMC_2024_2_EDII_Preliminar.pdf"
FICHA = D24 / "fichas/facom33407-estrutura-de-dados-ii.pdf"
EXTRACAO = Path(__file__).resolve().parent / "fixtures/extracao_bruta_FACOM33407-ED2_gpt-5.4-nano.json"
CATALOGO = D24 / "verificacoes_2024_2.json"


def _semear_catalogo(module, codigos):
    dados = json.loads(CATALOGO.read_text(encoding="utf-8"))
    for item in dados["verificacoes"]:
        if item["codigo"] in codigos:
            fontes = [{**f, "titulo": f.get("source_id")} for f in item["fontes"]]
            module.verificacoes_repo.add({**dados["comum"], **item, "fontes": fontes})


@pytest.fixture
def app_v2(application, monkeypatch):
    module, provider = application
    chamadas = []

    def analyze(prompt, **kwargs):
        chamadas.append(kwargs)
        return GenerationResult(EXTRACAO.read_text(encoding="utf-8"), {"prompt_tokens": 1, "completion_tokens": 1},
                                sent_parameters={"model": "fake"})
    monkeypatch.setattr(provider, "analyze", analyze)

    return module, module.app.test_client(), chamadas


def _upload_ficha(client):
    with FICHA.open("rb") as f:
        return client.post("/api/fichas", data={"subject": "Estrutura de Dados II",
                                                "file": (f, FICHA.name)},
                           content_type="multipart/form-data")


def test_verify_v2_ponta_a_ponta_com_ficha_enviada_pela_api(app_v2):
    module, client, chamadas = app_v2
    r = _upload_ficha(client)
    assert r.status_code == 200, r.json
    assert r.json["filename"] == FICHA.name
    _semear_catalogo(module, {"normas_citadas", "ementa_ficha", "bibliografia_ficha", "atividades_avaliativas",
                              "bibliografia_destaque", "atendimento_total_docente", "integralizacao_carga_horaria"})
    with PLANO.open("rb") as f:
        r = client.post("/api/verify", data={"file": (f, PLANO.name), "course": "BSI", "no_cache": "1",
                                             "conjunto": "e2e"},
                        content_type="multipart/form-data")
    assert r.status_code == 200, r.json
    rel = r.json
    assert len(chamadas) >= 1 and chamadas[0]["schema"]["type"] == "object"
    assert rel["semestre"] == "2024/2" and rel["curso"] == "BSI"
    assert rel["ficha"] == "Estrutura de Dados II"
    status = {}
    for a in rel["achados"]:
        status.setdefault(a["verificacao"], set()).add(a["status"])

    for v in ("normas_citadas", "atividades_avaliativas", "bibliografia_destaque", "integralizacao_carga_horaria"):
        assert "problema" in status[v], v

    assert status["ementa_ficha"] == {"conforme"} and status["bibliografia_ficha"] == {"conforme"}

    assert status["atendimento_total_docente"] == {"conforme"}
    assert rel["veredito"] == "nao_ok" and rel["nada_medido"] is False
    assert "Veredito do plano: Não OK" in rel["markdown"]

    assert module.fatos_repo.get(hashlib.sha256(PLANO.read_bytes()).hexdigest(), "2024/2", "e2e")


def test_verify_v2_sem_arquivo_e_pdf_truncado_dao_400(app_v2):
    _, client, _ = app_v2
    assert client.post("/api/verify", data={}).status_code == 400
    truncado = FICHA.read_bytes()[: FICHA.stat().st_size // 3]
    r = client.post("/api/verify", data={"file": (io.BytesIO(truncado), "plano.pdf")},
                    content_type="multipart/form-data")
    assert r.status_code == 400 and "PDF" in r.json["error"]


def test_verify_v2_provedor_inexistente_da_400(app_v2):
    _, client, chamadas = app_v2
    with PLANO.open("rb") as f:
        r = client.post("/api/verify", data={"file": (f, PLANO.name), "provider": "nao_existe"},
                        content_type="multipart/form-data")
    assert r.status_code == 400 and "nao_existe" in r.json["error"]
    assert chamadas == []


def test_post_fichas_pdf_truncado_da_400(app_v2):
    _, client, _ = app_v2
    truncado = FICHA.read_bytes()[: FICHA.stat().st_size // 3]
    r = client.post("/api/fichas", data={"subject": "X", "file": (io.BytesIO(truncado), "gsi529-x.pdf")},
                    content_type="multipart/form-data")
    assert r.status_code == 400, r.json
