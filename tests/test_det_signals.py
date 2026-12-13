from utils.det_signals import (
    compute_section_signals,
    render_signals_block,
    compute_extraction_signals,
)


def test_identificacao_flags_outdated_congrad_73_2022():
    ident = (
        "Ano/Semestre:\n"
        "Observações:\n"
        "b) Disciplina ofertada de forma presencial cuja aprovação e execução "
        "seguem em conformidade com a Resolução CONGRAD nº 73/2022 que aprova "
        "os calendários acadêmicos para 2022/1, 2022/2, 2023/1 e 2023/2."
    )
    signals = compute_section_signals({"identificacao": ident}, semester="2024/2")
    assert "identificacao" in signals
    assert any("CONGRAD" in f or "desatualizad" in f for f in signals["identificacao"])


def test_identificacao_accepts_consun_87_2024():
    ident = (
        "Ano/Semestre:\n"
        "Observações:\n"
        "b) Disciplina ofertada de forma presencial cuja aprovação e execução "
        "seguem em conformidade com a Resolução CONSUN nº 87/2024 que aprova "
        "os calendários acadêmicos para 2024/1 e 2024/2."
    )
    signals = compute_section_signals({"identificacao": ident})
    assert "identificacao" not in signals


def test_metodologia_flags_pandemia():
    met = (
        "6. METODOLOGIA\n"
        "As aulas seguirão o protocolo de biossegurança da pandemia de COVID-19."
        + " " * 200
    )
    signals = compute_section_signals({"metodologia": met})
    assert "metodologia" in signals


def test_metodologia_flags_tdic_sem_link():
    met = (
        "6. METODOLOGIA\n"
        "As aulas ocorrerão na plataforma Microsoft Teams. O link será "
        "informado na primeira aula presencial." + " " * 200
    )
    signals = compute_section_signals({"metodologia": met})
    assert "metodologia" in signals


def test_metodologia_accepts_tdic_com_codigo():
    met = (
        "6. METODOLOGIA\n"
        "As aulas ocorrerão na plataforma Microsoft Teams. Código da equipe "
        "no Microsoft Teams: 2bh3kum7. Os alunos também usarão Moodle para "
        "os exercícios semanais." + " " * 200
    )
    signals = compute_section_signals({"metodologia": met})
    assert "metodologia" not in signals


def test_metodologia_atendimento_sem_sala_disparando():
    met = (
        "6. METODOLOGIA\n"
        "Aulas teóricas e práticas no laboratório 1B.\n"
        "6.2 Atendimento ao discente: o atendimento ocorrerá por e-mail.\n"
        "6.3 Plataformas digitais: Microsoft Teams, código 2bh3kum7.\n"
        + " " * 200
    )
    signals = compute_section_signals({"metodologia": met})
    assert "metodologia" in signals
    assert any("atendimento" in f.lower() for f in signals["metodologia"])


def test_metodologia_atendimento_com_sala_ok():
    met = (
        "6. METODOLOGIA\n"
        "6.2 Atendimento ao discente: o atendimento ocorrerá na sala 1B420, "
        "após agendamento por e-mail.\n"
        "6.3 Plataformas: https://teams.microsoft.com/l/team/2bh3kum7\n"
        + " " * 200
    )
    signals = compute_section_signals({"metodologia": met})

    if "metodologia" in signals:
        assert not any("atendimento" in f.lower() for f in signals["metodologia"])


def test_avaliacao_flags_template_antigo_sem_recup_detalhada():
    aval = (
        "7. AVALIAÇÃO\n"
        "Serão aplicadas duas provas escritas e um trabalho em grupo.\n"
        "Avaliação de recuperação: ao final do semestre.\n"
        + " " * 50
    )
    signals = compute_section_signals({"avaliacao": aval})
    assert "avaliacao" in signals
    assert any("recupera" in f.lower() for f in signals["avaliacao"])


def test_avaliacao_accepts_recuperacao_aprendizagem():
    aval = (
        "7. AVALIAÇÃO\n"
        "Duas provas P1 e P2.\n"
        "7.2 Recuperação de aprendizagem: será realizada uma prova "
        "substitutiva ao fim do semestre conforme Art. 141 da CONGRAD."
        + " " * 50
    )
    signals = compute_section_signals({"avaliacao": aval})
    assert "avaliacao" not in signals


def test_avaliacao_does_not_equate_segunda_chamada_with_recovery():
    aval = (
        "7. AVALIAÇÃO\n"
        "P1 + P2 + trabalho. Será garantida a segunda chamada para "
        "quem justificar ausência."
        + " " * 50
    )
    signals = compute_section_signals({"avaliacao": aval})
    assert "avaliacao" in signals


def test_avaliacao_accepts_ara():
    aval = (
        "7. AVALIAÇÃO\n"
        "Três provas. Alunos abaixo da média poderão realizar ARA "
        "(Atividade de Recuperação de Aprendizagem)."
        + " " * 50
    )
    signals = compute_section_signals({"avaliacao": aval})
    assert "avaliacao" not in signals


def test_bibliografia_flags_broken_url():
    biblio = (
        "BIBLIOGRAFIA\n"
        "Livro X. Disponível em: http s://minhabibliotecaufu.com.br/gatewa y/"
        "livro123"
    )
    signals = compute_extraction_signals({"bibliografia": biblio})
    assert signals


def test_bibliografia_accepts_valid_url():
    biblio = (
        "BIBLIOGRAFIA\n"
        "Livro X. Disponível em: https://minhabiblioteca.ufu.br/livro123"
    )
    signals = compute_extraction_signals({"bibliografia": biblio})
    assert not signals


def test_bibliografia_flags_hps_ocr_artifact():

    biblio = (
        "BIBLIOGRAFIA\n"
        "Livro X. Disponível em: hps://www.sistemas.ufu.br/biblioteca/"
        "9788577808427. Acesso em: 22 jul. 2022."
    )
    signals = compute_extraction_signals({"bibliografia": biblio})
    assert signals


def test_bibliografia_accepts_plain_http():
    biblio = (
        "BIBLIOGRAFIA\n"
        "Livro. http://example.com/foo/bar"
    )
    signals = compute_extraction_signals({"bibliografia": biblio})
    assert not signals


def test_bibliografia_flags_multiple_empty_disponivel():
    biblio = (
        "BIBLIOGRAFIA\n"
        "Básica\n"
        "BARBETTA, Pedro A. Estatística. 2010. E-book. Disponível em:\n"
        "11 jul. 2022.\n"
        "MONTGOMERY, Douglas C. Estatística aplicada. 2004. E-book. Disponível em:\n"
        "19 jul. 2022.\n"
    )
    signals = compute_extraction_signals({"bibliografia": biblio})
    assert signals
    assert any("Disponível em" in f for f in signals)


def test_bibliografia_accepts_single_empty_disponivel():

    biblio = (
        "BIBLIOGRAFIA\n"
        "Básica\n"
        "RIBEIRO, João A. Introdução à programação. LTC, 2019. E-book. "
        "Disponível em:\nAcesso em: 04 jul. 2022.\n"
    )
    signals = compute_extraction_signals({"bibliografia": biblio})
    assert not signals


def test_bibliografia_flags_no_bold_titles():

    biblio = (
        "BIBLIOGRAFIA\n"
        "Básica\n"
        "COULOURIS, G. et al. Distributed Systems: concepts and design.\n"
        "TANENBAUM, A. S.; STEEN, M. V. Sistemas distribuídos.\n"
        "TEL, G. Introduction to distributed algorithms.\n"
        "Complementar\n"
        "ANDERSON, R. J. Security engineering.\n"
        "BIRMAN, K. P. Reliable distributed systems.\n"
        "GOETZ, B. et al. Java concorrente na prática.\n"
        "HERLIHY, M.; SHAVIT, N. The art of multiprocessor programming.\n"
        "LYNCH, N. A. Distributed algorithms.\n"
    )
    signals = compute_extraction_signals({"bibliografia": biblio})
    assert not signals


def test_bibliografia_accepts_bold_titles_on_own_lines():

    biblio = (
        "BIBLIOGRAFIA\n"
        "Básica\n"
        "ASCENCIO, Ana F. G; CAMPOS, Edilene A. V. de. \n"
        "Fundamentos da programação\n"
        "de computadores.\n"
        "CELES, Waldemar; CERQUEIRA, Renato; RANGEL, José L. \n"
        "Introdução a estruturas\n"
        "de dados.\n"
        "SEBESTA, Robert W. \n"
        "Conceitos de linguagens de programação.\n"
        "Complementar\n"
        "BACKES, André. \n"
        "Linguagem C: completa e descomplicada.\n"
        "GUIMARÃES, Ângelo M. \n"
        "Algoritmos e estruturas\n"
        "de dados.\n"
    )
    signals = compute_extraction_signals({"bibliografia": biblio})
    assert not signals


def test_render_signals_block_includes_section_name():
    signals = {"metodologia": ["TDIC"], "bibliografia": ["URL quebrada"]}
    block = render_signals_block(signals)
    assert "CHECAGENS DETERMINÍSTICAS" in block
    assert "Metodologia" in block
    assert "Bibliografia" in block


    assert "evidência objetiva" in block
    assert "TDIC" in block
    assert "URL quebrada" in block
