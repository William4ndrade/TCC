import pytest

from verificacao.calendario import Calendario, parse_data
from verificacao.catalogo import validar_parametros, validar_verificacao
from verificacao.extracao import validar_extracao
from verificacao.medidas import VERIFICADORES, Contexto
from verificacao.motor import executar, veredito

PERIODOS = [["09 de dezembro de 2024", "20 de dezembro de 2024"], ["03 de fevereiro de 2025", "12/05/2025"]]
FERIADOS = ["03/03/2025", "04/03/2025", "05/03/2025", "18/04/2025", "19/04/2025", "21/04/2025", "01/05/2025"]
TABELA = [[30, 36, 6], [45, 54, 9], [60, 72, 12]]


def test_parametro_numerico_precisa_estar_na_fonte():
    validar_parametros({"pontos": 50}, ["não deverá ultrapassar 50 (cinquenta) pontos"])
    with pytest.raises(ValueError, match="não aparece"):
        validar_parametros({"pontos": 40}, ["não deverá ultrapassar 50 (cinquenta) pontos"])


def test_parametro_por_extenso_e_data_literal():
    validar_parametros({"horas": 1}, ["pelo menos uma hora por disciplina"])
    validar_parametros({"fim": "12/05/2025"}, ["até o último dia letivo, 12/05/2025"])
    with pytest.raises(ValueError, match="literalmente"):
        validar_parametros({"fim": "13/05/2025"}, ["até o último dia letivo, 12/05/2025"])


def test_trecho_precisa_existir_na_fonte():
    fonte = {"public_id": "x", "title": "Instruções", "full_text": "Atendimento  ao discente: devem ser indicados dia(s)"}
    base = {"codigo": "atendimento_completo", "titulo": "t", "criterio": "c", "version": "v",
            "verificador": "atendimento_completo", "parametros": {}}
    spec = validar_verificacao({**base, "fontes": [{"source_id": "x", "quote": "Atendimento ao discente: devem ser"}]},
                               obter_fonte=lambda _: fonte, obter_requisito=lambda _: None,
                               verificadores=VERIFICADORES)
    assert spec["fontes"][0]["titulo"] == "Instruções" and spec["reviewed"] is False
    with pytest.raises(ValueError, match="não localizado"):
        validar_verificacao({**base, "fontes": [{"source_id": "x", "quote": "trecho que não existe na fonte"}]},
                            obter_fonte=lambda _: fonte, obter_requisito=lambda _: None,
                            verificadores=VERIFICADORES)


def test_calendario_2024_2_da_15_encontros_nos_dias_do_revisor():
    por_dia = Calendario(PERIODOS, FERIADOS).aulas_por_dia_semana()
    assert por_dia["segunda"] == por_dia["quarta"] == por_dia["sexta"] == por_dia["terca"] == 15


def test_parse_data_formatos_da_fonte():
    assert parse_data("09 de dezembro de 2024").isoformat() == "2024-12-09"
    assert parse_data("12/05/2025").isoformat() == "2025-05-12"
    assert parse_data("31/02/2025") is None


PLANO = ("Aulas presenciais às Segundas-feiras e Quartas-feiras, das 13:10 às 14:50.\n"
         "1 - Atividades (64 horas-aula)\n2 - Atividades AAE (8 horas-aula)\n"
         "O atendimento ocorrerá na Quarta-feira das 11h00 às 12:00, na sala 1A410.")


def test_extracao_descarta_trecho_inventado_e_horario_fora_do_trecho():
    bruto = {"docente": {"nome": None, "trecho": None},
             "aulas_regulares": [{"dia_semana": "segunda", "inicio": "13:10", "fim": "14:50",
                                  "trecho": "Aulas presenciais às Segundas-feiras e Quartas-feiras, das 13:10 às 14:50."},
                                 {"dia_semana": "sexta", "inicio": "08:00", "fim": "10:00",
                                  "trecho": "Aulas às sextas das 8h às 10h"}],
             "carga_declarada": [{"componente": "presencial", "horas_aula": 60, "horas": None, "descricao": None,
                                  "trecho": "1 - Atividades (64 horas-aula)"}],
             "atendimento": [{"dia_semana": "quarta", "inicio": "11:00", "fim": "12:00", "local": "sala 9Z999",
                              "presencial": True, "somente_com_agendamento": False,
                              "trecho": "O atendimento ocorrerá na Quarta-feira das 11h00 às 12:00, na sala 1A410."}],
             "plataformas": [], "atividades_avaliativas": [], "recuperacao": [],
             "regra_nota_final": {"texto": None, "trecho": None},
             "cronograma": {"existe": False, "discrimina_conteudo_por_aula": False, "trecho": None}}
    fatos = validar_extracao(bruto, PLANO)
    assert len(fatos["aulas_regulares"]) == 1
    assert fatos["carga_declarada"][0]["horas_aula"] == "nao_verificado"
    assert fatos["atendimento"][0]["inicio"] == "11:00"
    assert fatos["atendimento"][0]["local"] == "nao_verificado"
    assert len(fatos["validacao"]) == 3


def test_pontos_e_carga_repetida_ficam_fora_da_soma():
    plano = ("Atividades acadêmicas extras (AAE) – 12 horas/aula. "
             "Atividades acadêmicas extras (AAE): 20 pontos. "
             "b) Realização das AAE equivalentes a 12 horas-aula.")
    carga = lambda trecho, valor, unidade, repete=False: {
        "componente": "aae", "unidade": unidade, "repete_quantidade_ja_listada": repete,
        "horas_aula": valor, "horas": None, "descricao": None, "trecho": trecho}
    bruto = {"carga_declarada": [
        carga("Atividades acadêmicas extras (AAE) – 12 horas/aula.", 12, "horas_aula"),
        carga("Atividades acadêmicas extras (AAE): 20 pontos", 20, "pontos"),
        carga("b) Realização das AAE equivalentes a 12 horas-aula.", 12, "horas_aula", repete=True)]}
    fatos = validar_extracao(bruto, plano)
    assert [i["horas_aula"] for i in fatos["carga_declarada"]] == [12]
    assert len(fatos["carga_fora_da_soma"]) == 2
    assert not fatos["descartados"]


def _ctx(fatos, **extra):
    ident = "IDENTIFICAÇÃO Teórica: 60 Prática: 0 Total: 60"
    return Contexto(plan_text=ident, sections={"identificacao": ident, "metodologia": ""},
                    pages=[{"number": 1, "text": ident}], fatos=fatos, semestre="2024/2", **extra)


def _aulas(*dias, inicio="13:10", fim="14:50"):
    return [{"dia_semana": d, "inicio": inicio, "fim": fim, "trecho": f"{d} {inicio} {fim}"} for d in dias]


def test_integralizacao_reproduz_a_conta_do_revisor_no_tecd():
    fatos = {"aulas_regulares": [{"dia_semana": "quarta", "inicio": "08:50", "fim": "10:40", "trecho": "q"},
                                 {"dia_semana": "quinta", "inicio": "10:40", "fim": "12:20", "trecho": "q"}],
             "carga_declarada": [{"componente": "presencial", "horas_aula": 62, "trecho": "62"},
                                 {"componente": "aae", "horas_aula": 10, "trecho": "10"}]}
    achados = VERIFICADORES["integralizacao_carga_horaria"](
        _ctx(fatos), {"tabela_aae": TABELA, "periodos": PERIODOS, "feriados": FERIADOS})
    mensagens = " ".join(a["mensagem"] for a in achados)
    assert {a["status"] for a in achados} == {"problema"}
    assert "comporta 60 h-a" in mensagens and "necessária: 12 h-a; declarada: 10" in mensagens
    assert "62 h-a presenciais, acima" in mensagens


def test_integralizacao_conforme_quando_complemento_cobre():
    fatos = {"aulas_regulares": _aulas("segunda", "quarta"),
             "carga_declarada": [{"componente": "aae", "horas_aula": 12, "trecho": "12"}]}
    achados = VERIFICADORES["integralizacao_carga_horaria"](
        _ctx(fatos), {"tabela_aae": TABELA, "periodos": PERIODOS, "feriados": FERIADOS})
    assert [a["status"] for a in achados] == ["conforme"]


def test_atendimento_sem_sala_e_curto():
    fatos = {"atendimento": [{"dia_semana": "quinta", "inicio": "09:40", "fim": "10:20", "local": None,
                              "presencial": True, "somente_com_agendamento": False, "trecho": "quinta"}]}
    achados = VERIFICADORES["atendimento_completo"](_ctx(fatos), {"horas_minimas": 1})
    assert len(achados) == 2 and "local (sala)" in achados[0]["mensagem"] and "40 min" in achados[1]["mensagem"]


def test_atendimento_total_docente_detecta_horario_repetido_em_duas_disciplinas():
    slot = {"dia_semana": "quarta", "inicio": "11:00", "fim": "12:00", "presencial": True,
            "somente_com_agendamento": False, "trecho": "quarta 11h"}
    planos = [{"plano_sha256": "a", "codigo_disciplina": "GSI529", "arquivo": "SD.pdf", "fatos": {"atendimento": [slot]}},
              {"plano_sha256": "b", "codigo_disciplina": "FACOM33407", "arquivo": "ED2.pdf", "fatos": {"atendimento": [slot]}}]
    ctx = _ctx({"docente": "Docente", "atendimento": [slot]}, planos_do_docente=planos, plano_sha256="a")
    achado = VERIFICADORES["atendimento_total_docente"](ctx, {"horas_minimas_por_disciplina": 1})[0]
    assert achado["status"] == "problema" and "60 min" in achado["mensagem"] and "ED2.pdf" in achado["mensagem"]

    outro = dict(slot, inicio="11:30", fim="13:00")
    planos[1]["fatos"] = {"atendimento": [outro]}
    assert VERIFICADORES["atendimento_total_docente"](ctx, {"horas_minimas_por_disciplina": 1})[0]["status"] == "conforme"


def test_pontuacao_e_recuperacao():
    fatos = {"atividades_avaliativas": [{"nome": "P1", "pontos": 60, "trecho": "P1 60"},
                                        {"nome": "T", "pontos": 30, "trecho": "T 30"}],
             "recuperacao": [{"descricao": "Rec", "data": "07/05/2025", "horario": None, "pontos": None,
                              "uso_na_nota_final": "nao_informado", "trecho_uso_na_nota": None,
                              "trecho": "Rec 07/05"}]}
    pontos = VERIFICADORES["pontuacao_avaliacoes"](_ctx(fatos), {"pontos_total": 100, "pontos_max_por_atividade": 50})
    assert len(pontos) == 2
    rec = VERIFICADORES["recuperacao"](_ctx(fatos), {"minimo_atividades": 1, "elementos": {
        "data": "data", "uso_na_nota_final": "valor ou forma de uso no cálculo da nota final"}})[0]
    assert rec["status"] == "problema" and "valor ou forma de uso" in rec["mensagem"]
    fatos["recuperacao"][0].update(uso_na_nota_final="limita_nota_final")
    rec = VERIFICADORES["recuperacao"](_ctx(fatos), {"minimo_atividades": 1, "elementos": {
        "data": "data", "uso_na_nota_final": "valor ou forma de uso no cálculo da nota final"}})[0]
    assert rec["status"] == "conforme"


def test_url_abnt_malformada_no_pdf_vira_problema_e_e_reparada():
    from verificacao.medidas import urls_abnt
    texto = ("E-book. Disponível em: hƩp s://www .sistemas.ufu.br/\n biblioteca-\n gatewa y/minha/978-85. "
             "Acesso em: 21 jul. 2022.")
    [url] = urls_abnt(texto)
    assert not url["valida"] and url["url"] == "https://www.sistemas.ufu.br/biblioteca-gateway/minha/978-85"
    ctx = _ctx({})
    ctx.sections["bibliografia"] = texto
    achados = VERIFICADORES["links_bibliografia"](ctx, {})
    assert achados[0]["status"] == "problema" and "malformadas" in achados[0]["mensagem"]


def test_valor_nao_verificado_nao_vira_acusacao():
    fatos = {"plataformas": [{"nome": "Teams", "forma_de_acesso": "nao_verificado", "trecho": "Teams"}]}
    assert VERIFICADORES["tdic_acesso"](_ctx(fatos), {})[0]["status"] == "nao_medivel"


def test_motor_consolida_criterio_e_isola_verificador_quebrado():
    catalogo = [{"id": "1", "codigo": "tdic_acesso", "titulo": "t", "criterio": "Metodologia (TDIC)",
                 "verificador": "tdic_acesso", "parametros": {}, "fontes": [], "reviewed": False},
                {"id": "2", "codigo": "aae_maximo", "titulo": "t", "criterio": "Metodologia (organização das aulas)",
                 "verificador": "aae_maximo", "parametros": {}, "fontes": [], "reviewed": False}]
    relatorio = executar(catalogo, _ctx({"plataformas": [{"nome": "Teams", "forma_de_acesso": None, "trecho": "Teams"}]}))
    assert relatorio["criterios"]["Metodologia (TDIC)"] == "nao_ok"
    assert relatorio["criterios"]["Metodologia (organização das aulas)"] == "nao_ok"
    assert relatorio["secoes"]["metodologia"] == "nao_ok"
    assert veredito([{"status": "nao_medivel"}]) == "nao_ok"
    assert veredito([{"status": "problema", "gravidade": "observacao"}]) == "ok"


def test_enum_de_uso_da_nota_precisa_de_frase_que_o_sustente():
    from verificacao.extracao import sustenta_uso
    elegibilidade = "Será realizada uma avaliação de recuperação para os alunos que não tenham atingido 60 pontos"
    assert not sustenta_uso("substitui_nota", elegibilidade)
    assert sustenta_uso("substitui_nota", "ficará em substituição da pior nota dentre os 3 trabalhos")
    assert sustenta_uso("limita_nota_final", "a nota final na disciplina não poderá ser maior que 60")
    assert sustenta_uso("limita_nota_final", "sua nota final estará restrita a 60 pontos")


def test_reperguntar_uso_nota_nenhuma_frase_vira_nao_informado():
    from verificacao.extracao import Validador, reperguntar_uso_nota
    from providers.base import GenerationResult

    class Falso:
        def analyze(self, *a, **k):
            return GenerationResult('{"frase": null, "uso_na_nota_final": "nao_informado"}')
    assert reperguntar_uso_nota(Falso(), "texto", Validador("texto"))["uso_na_nota_final"] == "nao_informado"


def test_texto_institucional_por_frequencia_entre_fichas():
    from verificacao.fichas import boilerplate
    from verificacao.medidas import _institucional
    rodape = "Universidade Federal de Uberlândia Avenida João Naves de Ávila 2121 Bairro Santa Mônica"
    temas = [f"topico{i} conceito{i} metodo{i} aplicacao{i}" for i in range(50)]
    fichas = [f"{rodape}\nEMENTA\n{temas[i]}." for i in range(30)] + [f"EMENTA\n{temas[i]}." for i in range(30, 50)]
    b = boilerplate(fichas)
    assert _institucional("avila rf 2121 bairro santa monica 36408 kg", b)
    assert not _institucional("topico3 conceito3 metodo3", b)


def test_cruzamento_de_atendimento_sem_horario_nao_acusa():
    slot = {"dia_semana": "quarta", "inicio": "11:00", "fim": "12:00", "presencial": True,
            "somente_com_agendamento": False, "trecho": "quarta 11h"}
    planos = [{"plano_sha256": "a", "codigo_disciplina": "A", "arquivo": "A.pdf", "fatos": {"atendimento": [slot]}},
              {"plano_sha256": "b", "codigo_disciplina": "B", "arquivo": "B.pdf",
               "fatos": {"atendimento": [dict(slot, somente_com_agendamento=True)]}}]
    ctx = _ctx({"docente": "X", "atendimento": [slot]}, planos_do_docente=planos, plano_sha256="a")
    achado = VERIFICADORES["atendimento_total_docente"](ctx, {"horas_minimas_por_disciplina": 1})[0]
    assert achado["status"] == "nao_medivel" and "B.pdf" in achado["mensagem"]


def test_forma_de_acesso_precisa_falar_de_acesso():
    plano = ("Trabalhos disponibilizadas pelo Microsoft Teams, para estudo. "
             "Moodle: chave de acesso a ser divulgada em aula.")
    plataforma = lambda nome, frase, trecho: {"nome": nome, "forma_de_acesso": frase, "trecho": trecho}
    bruto = {"plataformas": [
        plataforma("Teams", "Trabalhos disponibilizadas pelo Microsoft Teams", "Trabalhos disponibilizadas pelo Microsoft Teams"),
        plataforma("Moodle", "chave de acesso a ser divulgada em aula", "Moodle: chave de acesso a ser divulgada em aula.")]}
    fatos = validar_extracao(bruto, plano)
    assert [p["forma_de_acesso"] for p in fatos["plataformas"]] == [None, "chave de acesso a ser divulgada em aula"]


def test_aulas_incompletas_sao_reperguntadas():
    import json as _json
    from types import SimpleNamespace
    from verificacao.extracao import SCHEMA_AULAS, extrair
    frase = "As atividades acontecerão às quartas-feiras e sextas-feiras, de 13:10 às 14:50."
    plano = "PLANO " + frase + " " * 300
    geral = {"aulas_regulares": [
        {"dia_semana": "quarta", "inicio": "13:10", "fim": "14:50", "trecho": frase},
        {"dia_semana": "sexta", "inicio": None, "fim": None, "trecho": frase}]}
    focada = {"aulas_regulares": [
        {"dia_semana": d, "inicio": "13:10", "fim": "14:50", "trecho": frase} for d in ("quarta", "sexta")]}

    class Falso:
        id, default_model = "falso", "m"
        def analyze(self, prompt, *, schema, **_):
            corpo = focada if schema is SCHEMA_AULAS else geral
            return SimpleNamespace(text=_json.dumps(corpo), sent_parameters={"model": "m"})

    fatos = extrair(Falso(), plano)
    assert [a["dia_semana"] for a in fatos["aulas_regulares"]] == ["quarta", "sexta"]
    assert fatos["aulas_reperguntadas"]
