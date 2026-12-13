import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

from utils.file_reader import read_file
from utils.requirements import applicable_requirements, validate_requirement

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
from seed_requisitos import corpo

ARQ = json.loads((RAIZ / "data/BSI_SM_2026_2/requisitos_v1_2026_2.json").read_text(encoding="utf-8"))
CHECKLIST = RAIZ / "data/BSI_MC_2024_2/orientações/Checklist_PlanosEnsino_BSIMC_2024_2.xlsx"
ESPERADOS = {
    "avaliacao_atividades_avaliativas", "avaliacao_recuperacao_de_aprendizagem", "bibliografia_basica",
    "bibliografia_complementar", "bibliografia_digital_opcional", "ementa", "identificacao", "justificativa",
    "metodologia_atendimento", "metodologia_cronograma", "metodologia_organizacao_das_aulas", "metodologia_tdic",
    "modelo_do_plano", "objetivos", "programa"}
SM_2026_2 = {"course": "BSI", "campus": "Santa Mônica", "curriculum": None, "semester": "2026/2"}


@pytest.fixture(scope="module")
def specs():
    fonte = {"public_id": ARQ["fontes_alias"]["checklist"], "title": "Checklist", "curso": "BSI",
             "full_text": read_file(str(CHECKLIST))}
    saida = []
    for item in ARQ["requisitos"]:
        spec = validate_requirement(corpo(item, ARQ["comum"], ARQ["fontes_alias"]), fonte)
        saida.append({**spec, "codigo": item["codigo"]})
    return saida


def test_lista_ativa_em_santa_monica_2026_2(specs):
    aplicaveis, pendentes = applicable_requirements(specs, SM_2026_2)
    assert aplicaveis and not pendentes
    assert {r["codigo"] for r in aplicaveis} == ESPERADOS


def test_sem_campus_no_contexto_nada_se_resolve(specs):
    aplicaveis, pendentes = applicable_requirements(specs, {**SM_2026_2, "campus": None})
    assert not aplicaveis and len(pendentes) == len(ESPERADOS)


def test_fora_de_2026_2_nada_se_aplica(specs):
    aplicaveis, pendentes = applicable_requirements(specs, {**SM_2026_2, "semester": "2024/2"})
    assert not aplicaveis and not pendentes


def test_exclusoes_e_hash_da_lista_canonica():
    assert [e["codigo"] for e in ARQ["excluidos"]] == ["abnt_destaque_referencias"]
    recortados = {i["codigo"] for i in ARQ["requisitos"] if "recorte" in i}
    assert recortados == {"metodologia_cronograma", "metodologia_organizacao_das_aulas"}
    assert not any(re.search(r"feriado|calend", i["quote"], re.I) for i in ARQ["requisitos"])
    comum = ARQ["comum"]
    lista = [{"codigo": i["codigo"], "quote": re.sub(r"\s+", " ", i["quote"]).strip(), "sections": i["sections"],
              **{k: comum[k] for k in ("course", "campus", "curriculum", "valid_from", "valid_to")}}
             for i in ARQ["requisitos"]]
    canonica = json.dumps(sorted(lista, key=lambda x: x["codigo"]), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"))
    assert hashlib.sha256(canonica.encode()).hexdigest() == ARQ["sha256_lista_canonica"]
