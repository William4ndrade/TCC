import pytest

from utils.doc_checks import (
    BOLD_FLAG,
    ITALIC_FLAG,
    bibliography_facts,
    compare_bibliography,
    entry_present,
    highlight_titles,
    render_facts,
    split_entries,
)

FICHA_BIB = """4. BIBLIOGRAFIA BÁSICA
ASCENCIO, Ana F. G; CAMPOS, Edilene A. V. de. Fundamentos da programação de computadores:
algoritmos, Pascal, C/C++ (padrão ANSI) e Java. 3. ed. São Paulo: Pearson, 2012.
SEBESTA, Robert W. Conceitos de linguagens de programação. 9. ed. Porto Alegre: Bookman, 2011.
"""


PLANO_BIB = """8. BIBLIOGRAFIA
 Básica
 ASCENCIO,  Ana F. G; CAMPOS, Edilene A. V. de. Fundamentos da programação
 de computadores: algoritmos, Pascal, C/C++ (padrão  ANSI) e Java. 3. ed.
 São  Paulo: Pearson, 2012.
 SEBESTA, Robert W. Conceitos de linguagens de  programação. 9. ed. Porto
 Alegre: Bookman,            2011.
"""


def span(text, bold=False, italic=False):
    flags = (BOLD_FLAG if bold else 0) | (ITALIC_FLAG if italic else 0)
    return {"text": text, "flags": flags}


def pages(spans):
    return [{"number": 1, "spans": spans}]


def test_split_entries_separa_por_sobrenome_abnt():
    assert len(split_entries(FICHA_BIB)) == 2


def test_split_entries_descarta_cabecalho_do_sei():
    ruido = ("[Página 1]\n10/03/2023, 15:11\nSEI/UFU - 4053256 - Ficha de Componente "
             "Curricular\nhttps://www.sei.ufu.br/sei/controlador.php?acao=documento\n")
    assert split_entries(ruido + FICHA_BIB) == split_entries(FICHA_BIB)


def test_split_entries_ignora_fragmento_curto():
    assert split_entries("SILVA, A. Curto.") == []


def test_referencia_e_localizada_apesar_das_quebras_do_pdf():


    resultado = compare_bibliography(FICHA_BIB, PLANO_BIB)
    assert resultado["expected"] == 2
    assert resultado["found"] == 2
    assert resultado["missing"] == []
    assert resultado["coverage"] == 1.0


def test_referencia_ausente_e_reportada_com_o_texto_da_ficha():
    plano = PLANO_BIB.replace("SEBESTA, Robert W. Conceitos de linguagens de  programação.", "")
    resultado = compare_bibliography(FICHA_BIB, plano)
    assert resultado["found"] == 1
    assert "SEBESTA" in resultado["missing"][0]


def test_entry_present_nao_casa_obra_diferente():
    assert not entry_present("KNUTH, Donald E. The art of computer programming. 1968.",
                             PLANO_BIB)


def test_ficha_sem_bibliografia_nao_inventa_exigencia():
    resultado = compare_bibliography("", PLANO_BIB)
    assert resultado["expected"] == 0
    assert resultado["coverage"] is None


def test_destaque_por_referencia_desconsidera_cabecalhos():

    doc = pages([
        span("BIBLIOGRAFIA", bold=True), span("Básica", bold=True),
        span("ASCENCIO, Ana F. G; CAMPOS, Edilene A. V. de. Fundamentos da programação "
             "de computadores: algoritmos, Pascal, C/C++ e Java. 3. ed. Pearson, 2012."),
        span("SEBESTA, Robert W. Conceitos de linguagens de programação. 9. ed. "
             "Porto Alegre: Bookman, 2011."),
    ])
    resultado = highlight_titles(doc)
    assert resultado["measurable"] is True
    assert resultado["entries"] == 2
    assert resultado["with_highlight"] == 0
    assert len(resultado["without_highlight"]) == 2


def test_destaque_no_titulo_da_obra_e_contabilizado():
    doc = pages([
        span("BIBLIOGRAFIA", bold=True),
        span("ASCENCIO, Ana F. G; CAMPOS, Edilene A. V. de. "),
        span("Fundamentos da programação de computadores", bold=True),
        span(": algoritmos, Pascal, C/C++ e Java. 3. ed. Pearson, 2012."),
    ])
    resultado = highlight_titles(doc)
    assert resultado["entries"] == 1
    assert resultado["with_highlight"] == 1
    assert resultado["ratio"] == 1.0


def test_sem_spans_o_destaque_e_declarado_nao_medivel():

    resultado = highlight_titles([{"number": 1, "spans": []}])
    assert resultado["measurable"] is False
    assert "sem spans" in resultado["reason"]


def test_italico_conta_como_destaque_valido():


    doc = pages([
        span("BIBLIOGRAFIA", bold=True),
        span("ASCENCIO, Ana F. G; CAMPOS, Edilene A. V. de. "),
        span("Fundamentos da programação de computadores", italic=True),
        span(": algoritmos, Pascal, C/C++ e Java. 3. ed. Pearson, 2012."),
    ])
    resultado = highlight_titles(doc)
    assert resultado["with_highlight"] == 1
    assert resultado["with_italic"] == 1 and resultado["with_bold"] == 0
    assert resultado["styles_used"] == ["itálico"]
    assert resultado["consistent"] is True


def test_mistura_de_estilos_e_sinalizada_como_inconsistente():

    doc = pages([
        span("BIBLIOGRAFIA", bold=True),
        span("ASCENCIO, Ana F. G. "), span("Fundamentos da programação", bold=True),
        span(". 3. ed. Pearson, 2012."),
        span("SEBESTA, Robert W. "), span("Conceitos de linguagens", italic=True),
        span(". 9. ed. Bookman, 2011."),
    ])
    resultado = highlight_titles(doc)
    assert resultado["with_highlight"] == 2
    assert sorted(resultado["styles_used"]) == ["itálico", "negrito"]
    assert resultado["consistent"] is False


def test_ausencia_de_negrito_e_italico_nao_afirma_ausencia_de_destaque():

    doc = pages([span("BIBLIOGRAFIA", bold=True),
                 span("ASCENCIO, Ana F. G; CAMPOS, Edilene A. V. de. Fundamentos da "
                      "programação de computadores: algoritmos e Java. Pearson, 2012.")])
    assert highlight_titles(doc)["underline_not_measurable"] is True
    linhas = " ".join(render_facts(bibliography_facts(FICHA_BIB, PLANO_BIB, doc)))
    assert "Sublinhado não é medível" in linhas


def test_render_facts_descreve_medicao_sem_emitir_veredito():
    doc = pages([span("BIBLIOGRAFIA", bold=True),
                 span("ASCENCIO, Ana F. G; CAMPOS, Edilene A. V. de. Fundamentos da "
                      "programação de computadores: algoritmos e Java. Pearson, 2012.")])
    linhas = " ".join(render_facts(bibliography_facts(FICHA_BIB, PLANO_BIB, doc)))
    assert "2/2" in linhas
    assert "0/1" in linhas
    for palavra in ("conforme", "desconforme", "irregular", "deve "):
        assert palavra not in linhas.lower()


def test_render_facts_avisa_quando_nao_pode_medir_destaque():
    linhas = render_facts(bibliography_facts(FICHA_BIB, PLANO_BIB, []))
    assert any("não pôde ser medido" in linha for linha in linhas)


def test_ficha_nao_segmentada_declara_que_nao_mediu():


    linhas = render_facts(bibliography_facts("", PLANO_BIB, []))
    texto = " ".join(linhas)
    assert "NÃO medida" in texto
    assert "não é evidência de ausência" in texto


def test_coleta_para_no_bloco_de_aprovacao():


    doc = pages([
        span("BIBLIOGRAFIA", bold=True),
        span("ASCENCIO, Ana F. G; CAMPOS, Edilene A. V. de. Fundamentos da programação "
             "de computadores: algoritmos, Pascal e Java. 3. ed. Pearson, 2012."),
        span("APROVAÇÃO", bold=True),
        span("Aprovado em reunião do Colegiado do Curso em 06/02/2025.", bold=True),
    ])
    resultado = highlight_titles(doc)
    assert resultado["entries"] == 1
    assert resultado["with_highlight"] == 0


def test_descritor_de_formato_nao_define_o_estilo():


    doc = pages([
        span("BIBLIOGRAFIA", bold=True),
        span("BARBETTA, Pedro A. "), span("Estatística", bold=True),
        span(" aplicada às ciências sociais. 9. ed. Florianópolis: UFSC, 2014. "),
        span("E-book", italic=True), span(". Disponível em: http://exemplo."),
        span("TRIOLA, Mario F. "), span("Introdução à estatística", bold=True),
        span(". 12. ed. Rio de Janeiro: LTC, 2017."),
    ])
    resultado = highlight_titles(doc)
    assert resultado["styles_used"] == ["negrito"]
    assert resultado["consistent"] is True
    assert resultado["with_italic"] == 0


FINAIS = __import__("pathlib").Path("data/BSI_MC_2024_2/finais")


@pytest.mark.skipif(not FINAIS.exists(), reason="corpus real ausente")
@pytest.mark.parametrize("arquivo,destacadas,total,estilos", [

    ("BSIMC_2024_2_API_Final.pdf", 8, 9, ["negrito"]),
    ("BSIMC_2024_2_SD_Final.pdf", 5, 8, ["negrito"]),
    ("BSIMC_2024_2_EDII_Final.pdf", 0, 8, []),
    ("BSIMC_2024_2_Estatística_Final.pdf", 8, 8, ["negrito"]),
])
def test_medicao_de_destaque_em_pdf_real(arquivo, destacadas, total, estilos):
    from utils.file_reader import read_document
    resultado = highlight_titles(read_document(str(FINAIS / arquivo))["pages"])
    assert (resultado["with_highlight"], resultado["entries"]) == (destacadas, total)
    assert resultado["styles_used"] == estilos
    assert resultado["consistent"] is True


from utils.doc_checks import identification_facts, normative_refs, render_identification_facts

_FICHA_ID = ("CÓDIGO: \nFACOM33101\nCOMPONENTE CURRICULAR:\nAlgoritmos e Programação I\n"
             "CH TOTAL TEÓRICA:\n30 horas\nCH TOTAL PRÁTICA:\n30 horas\nCH TOTAL:\n60 horas\n")
_ORIENT = [{"title": "Instruções 2024/2",
            "text": "respeitando as normas previstas na Resolução CONSUN Nº 87/2024 (SEI)"}]


def _plano_id(resolucao: str, nome: str = "ALGORITMOS E PROGRAMAÇÃO ICurricular:") -> str:
    return (f"IDENTIFICAÇÃO\nComponente\n {nome}\nUnidade\n FACOM\nOfertante:\n"
            f"Código: FACOM33101 Período/Série: 1 Turma: S\n"
            f"Teórica: 30 Prática: 30 Total: 60\nObservações: b) Disciplina ofertada "
            f"em conformidade com a {resolucao} que aprova os calendários.")


def test_normative_refs_formatos_ufu():
    refs = normative_refs("Resolução nº 30/2011/CONGRAD e Resolução CONSUN nº 87/2024 e "
                          "Decisão Administrativa COLCOBSIMC Nº 6/2021 e de novo "
                          "Resolução CONSUN nº\n87/2024")
    assert [r["key"] for r in refs] == [("resolucao", "CONGRAD", 30, "2011"),
                                        ("resolucao", "CONSUN", 87, "2024"),
                                        ("decisao administrativa", "COLCOBSIMC", 6, "2021")]


def test_identificacao_norma_ausente_das_orientacoes():
    facts = identification_facts(_FICHA_ID, _plano_id("Resolução CONGRAD nº 73/2022"), _ORIENT)
    assert facts["norms"] == [{"text": "Resolução CONGRAD nº 73/2022", "cited_by": []}]
    assert all(c["equal"] for c in facts["fields"].values())
    assert any("NÃO é citada" in line for line in render_identification_facts(facts))


def test_identificacao_norma_citada_pela_orientacao():
    facts = identification_facts(_FICHA_ID, _plano_id("Resolução CONSUN nº 87/2024"), _ORIENT)
    assert facts["norms"][0]["cited_by"] == ["Instruções 2024/2"]


def test_identificacao_nome_com_subtitulo_e_nome_divergente():
    com_subtitulo = identification_facts(
        _FICHA_ID, _plano_id("", "Algoritmos e Programação I - Turma Extra\nCurricular:"), [])
    assert com_subtitulo["fields"]["nome"]["equal"]
    divergente = identification_facts(
        _FICHA_ID, _plano_id("", "Algoritmos e Programação 1\nCurricular:"), [])
    nome = divergente["fields"]["nome"]
    assert not nome["equal"] and nome["plano"] == "algoritmos e programacao 1"
    assert nome["similarity"] > 0.9


def test_identificacao_ch_divergente_e_ficha_sem_codigo():
    facts = identification_facts("CH TOTAL TEÓRICA: 15\nCH TOTAL PRÁTICA: 115\nCH TOTAL: 130",
                                 _plano_id("").replace("Total: 60", "Total: 90"), [])
    assert not facts["fields"]["ch_total"]["equal"]
    assert not facts["fields"]["codigo"]["comparable"]
