from pathlib import Path

import pytest

from utils.file_reader import read_file
from verificacao.catalogo import validar_parametros
from verificacao.extracao import Validador, _compacto, _compacto_com_mapa

PRELIM = sorted((Path(__file__).resolve().parents[1] / "data/BSI_MC_2024_2/preliminares").glob("*.pdf"))


def test_fragmento_numerico_nao_casa_dentro_de_outro_numero():
    v = Validador("Prova 1 em 12/03/2025\nTrabalho final: 20 pontos\n")
    assert not v.no_plano("Prova 1\n20\n25")
    assert v.no_plano("Trabalho final\n20")


def test_fragmento_com_data_apos_quebra_de_pagina_continua_aceito():


    plano = ("Avaliação 1 (25 pontos), individual, a ser realizada durante aula presencial, no dia\n\n\n"
             "4 of 6    28/03/2025, 13:56\n[Página 5]\n        20/02/2024.\n        Avaliação 2 (25 pontos)")
    v = Validador(plano)
    assert v.no_plano("Avaliação 1 (25 pontos), individual, a ser realizada durante aula presencial, "
                      "no dia\n        20/02/2024.")
    assert not v.no_plano("Avaliação 1 (25 pontos), individual, a ser realizada durante aula presencial, "
                          "no dia\n        21/02/2024.")


def test_trecho_so_numerico_exige_numeros_inteiros():
    v = Validador("Data: 12/03/2025; horário 08:50")
    assert not v.no_plano("20 25")
    assert v.no_plano("12/03/2025") and v.no_plano("08:50")


@pytest.mark.parametrize("pdf", PRELIM, ids=lambda p: p.name)
def test_mapa_do_texto_compacto_e_fiel(pdf):
    texto = read_file(str(pdf))
    compacto, mapa = _compacto_com_mapa(texto)
    assert compacto == _compacto(texto) and len(mapa) == len(compacto)


@pytest.mark.parametrize("parametros,citacao,valido", [
    ({"pontos_max_por_atividade": 50}, "não deverá ultrapassar 50 (cinquenta) pontos para cursos", True),
    ({"pontos_max_por_atividade": 50}, "aulas de 50 minutos cada", False),
    ({"horas_minimas": 1}, "pelo menos, uma hora relógio de atendimento", True),
    ({"pontos_total": 100}, "serão distribuídos 100 (cem) pontos, em números inteiros", True),
    ({"minimo_atividades": 2}, "pelo menos, duas atividades avaliativas", True),
])
def test_parametro_com_unidade_no_nome_exige_a_unidade(parametros, citacao, valido):
    if valido:
        validar_parametros(parametros, [citacao])
    else:
        with pytest.raises(ValueError):
            validar_parametros(parametros, [citacao])
