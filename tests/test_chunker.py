from utils.chunker import (
    canonicalize_section_label,
    clean_pdf_noise,
    recursive_chunk,
    structural_chunk,
)


def test_canonicalize_exact_match():
    assert canonicalize_section_label("Ementa") == "ementa"
    assert canonicalize_section_label("EMENTA") == "ementa"


def test_canonicalize_accented_variant():
    assert canonicalize_section_label("Avaliação") == "avaliacao"
    assert canonicalize_section_label("AVALIACAO") == "avaliacao"
    assert canonicalize_section_label("Conteúdo Programático") == "programa"


def test_canonicalize_unknown_returns_none():
    assert canonicalize_section_label("Seção Aleatória") is None


def test_clean_pdf_noise_removes_sei_footer():
    raw = (
        "1. EMENTA\n"
        "Algoritmos e estruturas de dados.\n"
        "https://sei.ufu.br/sei/documento_conferir.php?id=123\n"
        "SEI/UFU 1234567 - Ficha\n"
        "[Página 2]\n"
        "2. OBJETIVOS\n"
        "Aprender algoritmos.\n"
    )
    cleaned = clean_pdf_noise(raw)
    assert "SEI/UFU" not in cleaned
    assert "sei.ufu.br" not in cleaned
    assert "[Página" not in cleaned
    assert "Algoritmos" in cleaned
    assert "OBJETIVOS" in cleaned


def test_structural_chunk_without_sections_is_generic():
    text = "Texto corrido sem nenhuma seção identificável." * 5
    chunks = structural_chunk(text, doc_type="generic", chunk_size=200, overlap=20)
    assert chunks, "deve produzir pelo menos um chunk"
    assert all(c["section_canonical"] == "generic" for c in chunks)
    assert all(c["doc_type"] == "generic" for c in chunks)


def test_structural_chunk_detects_sections():
    text = (
        "Universidade Federal de Uberlândia\n"
        "Ficha do componente\n\n"
        "1. EMENTA\n"
        "Introdução à análise de algoritmos.\n\n"
        "2. OBJETIVOS\n"
        "Compreender complexidade de algoritmos.\n\n"
        "3. BIBLIOGRAFIA BASICA\n"
        "Cormen et al., Introduction to Algorithms.\n"
    )
    chunks = structural_chunk(text, doc_type="ficha", chunk_size=1000, overlap=100)
    canonicals = {c["section_canonical"] for c in chunks}
    assert "ementa" in canonicals
    assert "objetivos" in canonicals
    assert "bibliografia_basica" in canonicals

    assert "identificacao" in canonicals


def test_structural_chunk_skips_aprovacao():
    text = (
        "1. EMENTA\nTexto A.\n\n"
        "2. APROVACAO\nAssinaturas etc.\n"
    )
    chunks = structural_chunk(text, doc_type="ficha")
    assert all(c["section_canonical"] != "aprovacao" for c in chunks)


def test_recursive_chunk_short_text_single_chunk():
    assert recursive_chunk("oi", chunk_size=100) == ["oi"]


def test_recursive_chunk_splits_long_text():
    text = "paragrafo A.\n\n" + "frase longa. " * 200
    chunks = recursive_chunk(text, chunk_size=300, overlap=40)
    assert len(chunks) > 1
    assert all(len(c) > 0 for c in chunks)
