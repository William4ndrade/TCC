import json
import re
from pathlib import Path

import pytest

from utils.file_reader import read_file
from verificacao.catalogo import validar_verificacao
from verificacao.medidas import VERIFICADORES

D = Path(__file__).resolve().parents[1] / "data/BSI_MC_2024_2"
ORIENT = D / "orientações"
CATALOGO = json.loads((D / "verificacoes_2024_2.json").read_text(encoding="utf-8"))
ARQUIVOS = {
    "checklist": ORIENT / "Checklist_PlanosEnsino_BSIMC_2024_2.xlsx",
    "instrucoes": ORIENT / "InstrucoesParaElaboracaoPlanoEnsino_2024_2.pdf",
}
TABELA_AAE = ("Carga horária da disciplina em horas Carga horária da disciplina em horas-aula "
              "Carga horária máxima de AAE em horas-aula 30 36 6 45 54 9 60 72 12")


def _norm(t):
    return re.sub(r"\s+", " ", t).strip()


@pytest.fixture(scope="module")
def fontes():
    alias = {v: k for k, v in CATALOGO["fontes_alias"].items()}
    textos = {nome: read_file(str(p), ordenar=False) for nome, p in ARQUIVOS.items()}
    return lambda source_id: {"public_id": source_id, "title": alias.get(source_id, source_id),
                              "full_text": textos[alias.get(source_id, source_id)]}


def test_tabela_de_aae_mantem_as_celulas_em_ordem_de_blocos():
    pdf = str(ARQUIVOS["instrucoes"])
    assert TABELA_AAE in _norm(read_file(pdf, ordenar=False))
    assert TABELA_AAE not in _norm(read_file(pdf))


@pytest.mark.parametrize("item", [v for v in CATALOGO["verificacoes"]
                                  if not any("requisito_id" in f for f in v["fontes"])],
                         ids=lambda v: v["codigo"])
def test_catalogo_2024_2_valida_com_orientacoes_lidas_no_cadastro(item, fontes):
    alias = CATALOGO["fontes_alias"]
    corpo = {**CATALOGO["comum"], **item,
             "fontes": [{**f, "source_id": alias.get(f["source_id"], f["source_id"])} for f in item["fontes"]]}
    validar_verificacao(corpo, obter_fonte=fontes, obter_requisito=lambda _id: None, verificadores=VERIFICADORES)
