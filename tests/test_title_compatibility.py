from utils.analyzer import (
    extract_plan_code,
    match_ficha_to_plan,
    _titles_compatible,
    _tokenize_title,
    extract_plan_title,
)


def test_tokenize_removes_code():
    toks = _tokenize_title("FACOM32804 - Segurança da Informação")
    assert "facom32804" not in toks
    assert toks == {"seguranca", "informacao"}


def test_tokenize_removes_stopwords_and_lowercases():
    toks = _tokenize_title("Atividades Curriculares de Extensão I")

    assert toks == {"atividades", "curriculares", "extensao"}


def test_tokenize_handles_empty():
    assert _tokenize_title("") == set()


def test_compatible_when_titles_identical():
    assert _titles_compatible("Segurança da Informação", "FACOM32804 - Segurança da Informação")


def test_compatible_when_plan_is_subset_of_ficha():

    assert _titles_compatible(
        "Atividades Curriculares de Extensão",
        "FACOM32301 - Atividades Curriculares de Extensão Informática e Sociedade",
    )


def test_incompatible_when_plan_has_extra_keyword():

    assert not _titles_compatible(
        "Auditoria e Segurança da Informação",
        "FACOM32804 - Segurança da Informação",
    )


def test_incompatible_when_plan_has_multiple_extras():
    assert not _titles_compatible(
        "Inteligência Artificial Aplicada à Robótica",
        "FACOM39050 - Inteligência Artificial",
    )


def test_compatible_when_plan_title_missing():

    assert _titles_compatible(None, "FACOM32804 - Segurança da Informação")
    assert _titles_compatible("", "FACOM32804 - Segurança da Informação")


def test_max_extra_tolerates_one_extra_token():

    assert _titles_compatible(
        "Auditoria e Segurança da Informação",
        "FACOM32804 - Segurança da Informação",
        max_extra=1,
    )


def test_incompatible_even_with_max_extra_when_two_excess():
    assert not _titles_compatible(
        "Auditoria e Gestão de Segurança da Informação",
        "FACOM32804 - Segurança da Informação",
        max_extra=1,
    )


def test_extract_title_basic():
    plan = "Componente Curricular:\nProgramação Orientada a Objetos\nUnidade:\n..."
    assert extract_plan_title(plan) == "Programação Orientada a Objetos"


def test_extract_title_inline():
    plan = "Componente Curricular: Banco de Dados I\nCódigo: FACOM32401"
    assert extract_plan_title(plan) == "Banco de Dados I"


def test_extract_title_returns_none_when_missing():
    assert extract_plan_title("plano sem cabeçalho identificável") is None
    assert extract_plan_title("") is None
    assert extract_plan_title(None) is None


def test_ti_abbreviation_expands():

    assert _titles_compatible(
        "Gerência de Projetos de Tecnologia da Informação",
        "FACOM32604 - Gerencia de Projetos em ti",
    )


def test_poo_abbreviation_expands():

    assert _titles_compatible(
        "POO",
        "FACOM32305 - Programacao Orientada a Objetos",
    )


def test_extract_plan_code_do_cabecalho():
    assert extract_plan_code("Código: GSI521 Período/Série: 5º") == "GSI521"
    assert extract_plan_code("Codigo: FACOM33407 Turma: S") == "FACOM33407"
    assert extract_plan_code("sem código aqui") is None


def test_titulo_com_rotulo_partido_pela_tabela():


    plano = ("1. IDENTIFICAÇÃO\n\n Componente\n Organização e Recuperação de Informação\n"
             " Curricular:\n Unidade\n Faculdade de Computação\n Ofertante:\n")
    assert extract_plan_title(plano) == "Organização e Recuperação de Informação"


def test_titulo_partido_nao_captura_frase_do_corpo():


    plano = ("1. IDENTIFICAÇÃO\n" + "x" * 3000 +
             "\n componente\n . Com a prova substitutiva a nota final não poderá.\n curricular:\n")
    assert extract_plan_title(plano) is None


class _RepoFalso:
    def __init__(self, fichas): self._fichas = fichas
    def list(self): return self._fichas
    def search(self, *a, **k):
        raise AssertionError("busca vetorial não deveria rodar com código conhecido")


def test_codigo_do_plano_decide_a_ficha_sem_busca_vetorial():
    repo = _RepoFalso([{"subject": "Sistemas Distribuidos 0",
                        "filename": "gsi529-sistemas-distribuidos_0.pdf"}])
    match = match_ficha_to_plan(repo, "Código: GSI529 Período/Série: 5º")
    assert match["subject"] == "Sistemas Distribuidos 0"
    assert match["matched_by"] == "codigo"


def test_codigo_ausente_do_catalogo_rejeita_em_vez_de_aproximar():


    repo = _RepoFalso([{"subject": "Programacao Orientada A Objetos Ii",
                        "filename": "facom33408-programacao-orientada-a-objetos-ii.pdf"}])
    assert match_ficha_to_plan(repo, "Código: GSI521 Período/Série: 5º") is None
