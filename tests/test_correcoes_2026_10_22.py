import sys
from pathlib import Path

import pytest

from fichas_manager import FichasManager
from verificacao.medidas import VERIFICADORES, Contexto, _declarado
from verificacao.motor import executar, render_markdown

TABELA = [[30, 36, 6], [45, 54, 9], [60, 72, 12]]
PERIODOS = [["09 de dezembro de 2024", "20 de dezembro de 2024"], ["03 de fevereiro de 2025", "12/05/2025"]]


def _ctx(fatos, semestre="2024/2", **extra):
    ident = "IDENTIFICAÇÃO Teórica: 60 Prática: 0 Total: 60"
    return Contexto(plan_text=ident, sections={"identificacao": ident, "metodologia": ""},
                    pages=[{"number": 1, "text": ident}], fatos=fatos, semestre=semestre, **extra)


class _RepoFichas:
    def __init__(self): self.gravado = None
    def upsert(self, **kw): self.gravado = kw; return kw


def test_ficha_pela_api_guarda_nome_original_e_nao_o_temporario(tmp_path):
    tmp = tmp_path / "tmpab12cd.txt"
    tmp.write_text("FICHA DE COMPONENTE CURRICULAR GSI529 Sistemas Distribuídos", encoding="utf-8")
    repo = _RepoFichas()
    FichasManager(repo).add_ficha("SD", str(tmp), filename="/x/gsi529-sistemas-distribuidos_0.pdf")
    assert repo.gravado["filename"] == "gsi529-sistemas-distribuidos_0.pdf"
    FichasManager(repo).add_ficha("SD", str(tmp))
    assert repo.gravado["filename"] == "tmpab12cd.txt"


def test_secao_nao_medida_e_abstencao_na_concordancia():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from verificar_lote import secao_abstida
    rel = {"secoes": {"ementa": "nao_ok", "avaliacao": "nao_ok", "bibliografia": "ok"},
           "secoes_sem_medida": ["ementa"],
           "problemas": [], "achados": [{"criterio": "Avaliação (recuperação de aprendizagem)",
                                         "status": "nao_medivel"}]}
    assert secao_abstida(rel, "ementa")
    assert secao_abstida(rel, "programa")
    assert not secao_abstida(rel, "bibliografia")
    legado = {"secoes": {"ementa": "nao_medido"}}
    assert secao_abstida(legado, "ementa")


def test_declarado_converte_horas_relogio_com_duracao_da_hora_aula():
    fatos = {"carga_declarada": [
        {"componente": "presencial", "unidade": "horas_aula", "horas_aula": 60, "horas": None, "trecho": "60 h-a"},
        {"componente": "aae", "unidade": "horas", "horas_aula": None, "horas": 10, "trecho": "AAE: 10 horas"}]}
    total, trechos = _declarado(_ctx(fatos), {"presencial", "aae"}, min_por_ha=50)
    assert total == 72 and isinstance(total, int)
    assert "AAE: 10 horas" in trechos


def test_declarado_em_horas_sem_duracao_nao_e_medivel():
    fatos = {"carga_declarada": [
        {"componente": "aae", "unidade": "horas", "horas_aula": None, "horas": 10, "trecho": "AAE: 10 horas"}]}
    assert _declarado(_ctx(fatos), {"aae"}) == (None, [])
    fatos["carga_declarada"][0]["horas"] = "nao_verificado"
    assert _declarado(_ctx(fatos), {"aae"}, min_por_ha=50) == (None, [])


def test_aae_maximo_conta_aae_declarada_em_horas():
    fatos = {"carga_declarada": [
        {"componente": "aae", "unidade": "horas", "horas_aula": None, "horas": 15, "trecho": "AAE de 15 horas"}]}
    achados = VERIFICADORES["aae_maximo"](_ctx(fatos), {"tabela_aae": TABELA})
    assert {a["status"] for a in achados} == {"problema"}
    assert "18" in achados[0]["mensagem"]


def _spec(codigo, verificador, criterio, **kw):
    return {"id": codigo, "codigo": codigo, "titulo": codigo, "criterio": criterio,
            "verificador": verificador, "parametros": kw.get("parametros", {}), "fontes": [],
            "reviewed": False, "course": "BSI", "valid_from": "2024/2", "valid_to": "2024/2"}


def test_plano_sem_nenhuma_medida_e_nao_ok_e_expoe_criterios_sem_medida():
    catalogo = [_spec("atendimento_total_docente", "atendimento_total_docente", "Metodologia (Atendimento)",
                      parametros={"horas_minimas_por_disciplina": 1})]
    rel = executar(catalogo, _ctx({"docente": None}), curso="BSI")
    assert rel["problemas"] == []
    assert rel["veredito"] == "nao_ok" and rel["nada_medido"] is True
    assert rel["criterios_sem_medida"] == ["Metodologia (Atendimento)"]
    md = render_markdown(rel, titulo="t")
    assert "Não OK (nada medido)" in md


def test_verificador_inexistente_vira_nao_medivel_sem_keyerror():
    rel = executar([_spec("x", "verificador_que_nao_existe", "Identificação")], _ctx({}), curso="BSI")
    assert rel["achados"][0]["status"] == "nao_medivel"
    assert "inexistente" in rel["achados"][0]["mensagem"]
    assert rel["veredito"] == "nao_ok"


def test_ui_usa_veredito_do_motor():
    html = (Path(__file__).resolve().parents[1] / "templates/verificar.html").read_text(encoding="utf-8")
    assert "function vereditoPlano" in html and "criterios_sem_medida" in html
    assert "Pendente (nada medido)" in html


def test_atendimento_total_docente_sem_semestre_e_nao_medivel():
    fatos = {"docente": {"nome": "Fulana"}, "atendimento": []}
    achados = VERIFICADORES["atendimento_total_docente"](_ctx(fatos, semestre=None),
                                                         {"horas_minimas_por_disciplina": 1})
    assert [a["status"] for a in achados] == ["nao_medivel"]
    assert "Semestre não identificado" in achados[0]["mensagem"]
