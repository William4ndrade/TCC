import json
from pathlib import Path

import pytest

from utils.file_reader import read_file
from utils.requirements import applicable_requirements
from verificacao.catalogo import validar_verificacao
from verificacao.medidas import VERIFICADORES

RAIZ = Path(__file__).resolve().parents[1]
ORIGEM = json.loads((RAIZ / "data/BSI_MC_2024_2/verificacoes_2024_2.json").read_text(encoding="utf-8"))
CAT = json.loads((RAIZ / "data/BSI_SM_2026_2/verificacoes_2026_2.json").read_text(encoding="utf-8"))
DESLIGADAS = {"datas_calendario", "integralizacao_carga_horaria", "normas_citadas", "bibliografia_destaque"}
ORIENT = RAIZ / "data/BSI_MC_2024_2/orientações"
ARQUIVOS = {"checklist": ORIENT / "Checklist_PlanosEnsino_BSIMC_2024_2.xlsx",
            "instrucoes": ORIENT / "InstrucoesParaElaboracaoPlanoEnsino_2024_2.pdf"}


@pytest.fixture(scope="module")
def specs():
    alias_inv = {v: k for k, v in CAT["fontes_alias"].items()}
    textos = {k: read_file(str(p), ordenar=False) for k, p in ARQUIVOS.items()}
    fonte = lambda sid: {"public_id": sid, "title": alias_inv[sid], "full_text": textos[alias_inv[sid]]}
    saida = []
    for item in CAT["verificacoes"]:
        corpo = {**CAT["comum"], **item,
                 "fontes": [{**f, "source_id": CAT["fontes_alias"][f["source_id"]]} for f in item["fontes"]]}
        saida.append(validar_verificacao(corpo, obter_fonte=fonte, obter_requisito=lambda _id: None,
                                         verificadores=VERIFICADORES))
    return saida


def test_desligadas_sao_exatamente_as_quatro_pedidas():
    assert {d["codigo"] for d in CAT["desligadas"]} == DESLIGADAS
    assert all(d["motivo"] for d in CAT["desligadas"])
    assert not DESLIGADAS & {v["codigo"] for v in CAT["verificacoes"]}


def test_verificacoes_ativas_sao_identicas_as_de_2024_2():
    origem = {v["codigo"]: v for v in ORIGEM["verificacoes"]}
    assert len(CAT["verificacoes"]) == 19
    assert all(v == origem[v["codigo"]] for v in CAT["verificacoes"])
    assert CAT["fontes_alias"] == ORIGEM["fontes_alias"]
    assert {k: v for k, v in CAT["comum"].items() if k not in ("valid_from", "valid_to", "version")} == \
        {k: v for k, v in ORIGEM["comum"].items() if k not in ("valid_from", "valid_to", "version")}


def test_catalogo_valida_e_vale_so_em_2026_2(specs):
    contexto = {"course": "BSI", "campus": None, "curriculum": None}
    aplicaveis, pendentes = applicable_requirements(specs, {**contexto, "semester": "2026/2"})
    assert len(aplicaveis) == 19 and not pendentes

    aplicaveis, pendentes = applicable_requirements(specs, {**contexto, "semester": "2024/2"})
    assert not aplicaveis and not pendentes
