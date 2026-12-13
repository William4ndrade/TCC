import json
import unicodedata
from functools import lru_cache
from pathlib import Path

import pytest

from utils.analyzer import _collect_sections, extract_plan_code
from utils.file_reader import read_document, read_file
from verificacao.fichas import boilerplate, secoes_ficha
from verificacao.medidas import VERIFICADORES, Contexto

RAIZ = Path(__file__).resolve().parents[1]
D24, D22 = RAIZ / "data/BSI_MC_2024_2", RAIZ / "data/BSI_MC_2022_2"
FIX = Path(__file__).resolve().parent / "fixtures"
NFC = lambda s: unicodedata.normalize("NFC", s)

pytestmark = pytest.mark.skipif(not (D24 / "gabarito_achados.json").exists(), reason="dados reais ausentes")


def _filho(pasta: Path, nome: str) -> Path:
    for p in pasta.iterdir():
        if NFC(p.name) == NFC(nome):
            return p
    raise FileNotFoundError(nome)


@lru_cache(None)
def _gabarito():
    return json.loads((D24 / "gabarito_achados.json").read_text(encoding="utf-8"))["planos"]


@lru_cache(None)
def _catalogo():
    return {v["codigo"]: v for v in json.loads((D24 / "verificacoes_2024_2.json").read_text())["verificacoes"]}


@lru_cache(None)
def _fichas():
    return {p.name: read_file(str(p)) for p in sorted((D24 / "fichas").glob("*.pdf"))}


@lru_cache(None)
def _orientacoes():
    return [{"title": p.stem, "text": read_file(str(p))} for p in sorted(_filho(D24, "orientações").glob("*.pdf"))]


@lru_cache(None)
def _ctx(codigo: str, ficha_2022: str | None = None) -> Contexto:
    doc = read_document(str(_filho(D24 / "preliminares", _gabarito()[codigo]["arquivo_preliminar"])))
    texto = doc["text"]
    if ficha_2022:
        ficha = read_file(str(D22 / "fichas" / ficha_2022))
    else:
        cod = (extract_plan_code(texto) or "").lower()
        ficha = next((t for n, t in _fichas().items() if cod and n.lower().startswith(cod)), "")
    fatos_path = FIX / f"fatos_{codigo}_2024_2.json"
    fatos = json.loads(fatos_path.read_text()) if fatos_path.exists() else {}
    return Contexto(plan_text=texto, sections=_collect_sections(texto, "plano"), pages=doc["pages"],
                    fatos=fatos, semestre="2024/2", ficha_text=ficha,
                    ficha_sections=secoes_ficha(ficha) if ficha else {}, orientacoes=_orientacoes(),
                    boilerplate=boilerplate(list(_fichas().values())))


def _status(codigo_verificacao: str, plano: str, ficha_2022=None) -> set:
    spec = _catalogo()[codigo_verificacao]
    return {a["status"] for a in VERIFICADORES[spec["verificador"]](_ctx(plano, ficha_2022), spec["parametros"])}


def _gab(plano: str, verificacao: str):
    return {a["gravidade"] for a in _gabarito()[plano]["achados"] if a["verificacao"] == verificacao}


def _casos_problema(verificacao, planos):
    for p in planos:
        assert "problema" in _gab(p, verificacao), (p, verificacao)
    return planos


@pytest.mark.parametrize("plano", _casos_problema("normas_citadas", ["FACOM33101-AP-1", "GSI529-SD", "FACOM33407-ED2"])
                         if (D24 / "gabarito_achados.json").exists() else [])
def test_normas_citadas_acha_resolucao_desatualizada_do_gabarito(plano):
    assert "problema" in _status("normas_citadas", plano)


@pytest.mark.parametrize("plano", ["FACOM31703-TCC1", "FACOM39031-TECD", "FACOM33408-POO2"])
def test_normas_citadas_conforme_sem_achado(plano):
    assert not _gab(plano, "normas_citadas")
    assert _status("normas_citadas", plano) == {"conforme"}


@pytest.mark.parametrize("plano", ["GSI529-SD", "FACOM33407-ED2", "FACOM31703-TCC1", "FACOM39031-TECD",
                                   "FACOM33408-POO2", "FACOM33106-PSI"])
def test_bibliografia_destaque_cobre_todos_os_problemas_do_gabarito(plano):
    assert "problema" in _gab(plano, "bibliografia_destaque")
    assert "problema" in _status("bibliografia_destaque", plano)


@pytest.mark.parametrize("plano", ["GSI534-GPTI", "GSI533-PDSI1", "GSI521-ORI", "GSI536-ASI"])
def test_bibliografia_destaque_conforme_sem_achado(plano):
    assert not _gab(plano, "bibliografia_destaque")
    assert _status("bibliografia_destaque", plano) == {"conforme"}


@pytest.mark.parametrize("verificacao", ["ementa_ficha", "objetivos_ficha", "programa_ficha"])
def test_texto_ficha_asi_com_ficha_2022_reproduz_os_tres_problemas(verificacao):

    assert "problema" in _gab("GSI536-ASI", verificacao)
    assert _status(verificacao, "GSI536-ASI", "gsi536-auditoria-e-seguranca-da-informacao.pdf") == {"problema"}


def test_texto_ficha_sem_ficha_nao_e_medivel():
    assert _status("ementa_ficha", "GSI536-ASI") == {"nao_medivel"}


@pytest.mark.parametrize("plano", ["FACOM33101-AP-1", "GSI529-SD", "FACOM33407-ED2"])
def test_texto_ficha_conforme_sem_achado(plano):
    for v in ("ementa_ficha", "objetivos_ficha", "programa_ficha"):
        assert not _gab(plano, v)
        assert _status(v, plano) == {"conforme"}


def test_campos_identificacao_pdsi1_com_ficha_2022_acusa_ch_trocada():
    assert "problema" in _gab("GSI533-PDSI1", "campos_identificacao")
    spec = _catalogo()["campos_identificacao"]
    achados = VERIFICADORES[spec["verificador"]](
        _ctx("GSI533-PDSI1", "gsi533-projeto-e-desenvolvimento-de-sistemas-1.pdf"), spec["parametros"])
    assert {a["status"] for a in achados} == {"problema"}
    assert any("CH" in a["mensagem"] for a in achados)


@pytest.mark.parametrize("plano", ["FACOM33101-AP-1", "GSI529-SD", "FACOM31703-TCC1"])
def test_campos_identificacao_conforme_sem_achado(plano):
    assert not _gab(plano, "campos_identificacao")
    assert _status("campos_identificacao", plano) == {"conforme"}


@pytest.mark.parametrize("plano", ["FACOM33101-AP-1", "GSI529-SD", "FACOM33407-ED2", "FACOM39031-TECD"])
def test_bibliografia_ficha_conforme_sem_achado(plano):
    assert not _gab(plano, "bibliografia_ficha")
    assert _status("bibliografia_ficha", plano) == {"conforme"}


def test_bibliografia_ficha_sem_ficha_nao_e_medivel():
    assert _status("bibliografia_ficha", "GSI521-ORI") == {"nao_medivel"}


def test_detalhamento_carga_pratica_ori_problema_do_gabarito():
    assert "problema" in _gab("GSI521-ORI", "detalhamento_carga_pratica")
    assert "problema" in _status("detalhamento_carga_pratica", "GSI521-ORI")


@pytest.mark.parametrize("plano", ["GSI529-SD", "FACOM39031-TECD"])
def test_detalhamento_carga_pratica_conforme_sem_achado(plano):
    assert not _gab(plano, "detalhamento_carga_pratica")
    assert _status("detalhamento_carga_pratica", plano) == {"conforme"}


def test_atividades_avaliativas_ed2_problema_do_gabarito():

    assert "problema" in _gab("FACOM33407-ED2", "atividades_avaliativas")
    spec = _catalogo()["atividades_avaliativas"]
    achados = VERIFICADORES["atividades_avaliativas"](_ctx("FACOM33407-ED2"), spec["parametros"])
    msg = " ".join(a["mensagem"] for a in achados if a["status"] == "problema")
    assert "tipo" in msg and "forma de entrega" in msg


def test_atividades_avaliativas_sd_sugestao_vira_problema():

    assert _gab("GSI529-SD", "atividades_avaliativas") == {"sugestao"}
    assert "problema" in _status("atividades_avaliativas", "GSI529-SD")


@pytest.mark.parametrize("plano", ["FACOM33407-ED2", "GSI529-SD", "GSI521-ORI", "GSI536-ASI"])
def test_datas_calendario_conforme_sem_achado(plano):
    assert not _gab(plano, "datas_calendario")
    assert _status("datas_calendario", plano) == {"conforme"}


@pytest.mark.parametrize("plano", ["GSI521-ORI", "GSI536-ASI"])
def test_cronograma_conteudo_problemas_do_gabarito(plano):
    assert "problema" in _gab(plano, "cronograma_conteudo")
    assert "problema" in _status("cronograma_conteudo", plano)


def test_cronograma_conteudo_ed2_com_fatos_reais():
    spec = _catalogo()["cronograma_conteudo"]
    achados = VERIFICADORES["cronograma_conteudo"](_ctx("FACOM33407-ED2"), spec["parametros"])
    assert {a["status"] for a in achados} == {"problema"}


@pytest.mark.parametrize("plano", ["FACOM33505-MD", "GSI529-SD", "FACOM33407-ED2", "GSI536-ASI"])
def test_secoes_modelo_e_justificativa_conformes(plano):

    assert not _gab(plano, "secoes_modelo") and not _gab(plano, "justificativa_preenchida")
    assert _status("secoes_modelo", plano) == {"conforme"}
    assert _status("justificativa_preenchida", plano) == {"conforme"}


def test_secao_preenchida_acusa_secao_vazia_no_plano_real():
    ctx = _ctx("FACOM33505-MD")
    vazio = Contexto(plan_text=ctx.plan_text, sections={**ctx.sections, "justificativa": ""}, pages=ctx.pages,
                     fatos={}, semestre="2024/2")
    spec = _catalogo()["justificativa_preenchida"]
    assert "problema" in {a["status"] for a in VERIFICADORES["secao_preenchida"](vazio, spec["parametros"])}


def test_secoes_modelo_acusa_secao_ausente_no_plano_real():
    ctx = _ctx("FACOM33505-MD")
    sem = {k: v for k, v in ctx.sections.items() if k != "bibliografia"}
    falta = Contexto(plan_text=ctx.plan_text, sections=sem, pages=ctx.pages, fatos={}, semestre="2024/2")
    spec = _catalogo()["secoes_modelo"]
    assert "problema" in {a["status"] for a in VERIFICADORES["secoes_modelo"](falta, spec["parametros"])}


def test_dados_2022_2_ficha_ed2_bate_com_plano_2024_2():

    ctx = _ctx("FACOM33407-ED2", "facom33407-estrutura-de-dados-ii.pdf")
    for v in ("ementa_ficha", "bibliografia_ficha"):
        spec = _catalogo()[v]
        assert {a["status"] for a in VERIFICADORES[spec["verificador"]](ctx, spec["parametros"])} == {"conforme"}
