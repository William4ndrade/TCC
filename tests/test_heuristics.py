from utils.heuristics import check_carga_horaria, parse_carga_horaria


def test_parse_carga_horaria_total_only():
    text = "Carga Horária Total: 60h"
    assert parse_carga_horaria(text).get("total") == 60


def test_parse_carga_horaria_generic_format():
    text = "CH: 60h semanais de aula"
    parsed = parse_carga_horaria(text)
    assert parsed.get("total") == 60 or parsed.get("weekly") is not None


def test_parse_carga_horaria_weekly():
    text = "Carga Horária Semanal: 4h"
    assert parse_carga_horaria(text).get("weekly") == 4


def test_parse_carga_horaria_weekly_inline():
    text = "A disciplina tem 4 horas semanais de aula presencial."
    assert parse_carga_horaria(text).get("weekly") == 4


def test_parse_carga_horaria_aae():
    text = "Atividades Acadêmicas Específicas (AAE): 12h"
    assert parse_carga_horaria(text).get("aae") == 12


def test_parse_carga_horaria_all_fields():
    text = (
        "Carga Horária Total: 60h\n"
        "Carga Horária Semanal: 4h\n"
        "AAE: 12h\n"
        "15 semanas letivas\n"
    )
    parsed = parse_carga_horaria(text)
    assert parsed == {"total": 60, "weekly": 4, "aae": 12, "weeks": 15}


def test_parse_carga_horaria_empty():
    assert parse_carga_horaria("") == {}


def test_parse_carga_horaria_no_match():
    assert parse_carga_horaria("um texto qualquer sem números relevantes") == {}


def test_check_carga_horaria_matching_totals_returns_no_findings():
    text = "Carga Horária Total: 60h\nCarga Horária Semanal: 4h"
    sig = check_carga_horaria(
        text,
        expected_total=60,
        expected_weekly=4,
        expected_weeks=15,
    )
    assert sig is not None
    assert "Nenhuma divergência" in sig


def test_check_carga_horaria_flags_total_mismatch():
    text = "Carga Horária Total: 80h"
    sig = check_carga_horaria(text, expected_total=60, expected_weeks=15, expected_weekly=4)
    assert sig is not None
    assert "Divergência" in sig
    assert "80h" in sig


def test_check_carga_horaria_flags_internal_inconsistency():
    text = "Carga Horária Total: 60h\nCarga Horária Semanal: 2h"
    sig = check_carga_horaria(text, expected_weeks=15)
    assert sig is not None

    assert "Inconsistência interna" in sig or "semanas" in sig.lower()


def test_check_carga_horaria_flags_missing_aae():
    text = "Carga Horária Total: 60h"
    sig = check_carga_horaria(text, expected_total=60, min_aae=12)
    assert sig is not None
    assert "AAE não declarada" in sig


def test_check_carga_horaria_flags_insufficient_aae():
    text = "Carga Horária Total: 60h\nAAE: 4h"
    sig = check_carga_horaria(text, expected_total=60, min_aae=12)
    assert sig is not None
    assert "AAE insuficiente" in sig


def test_check_carga_horaria_no_data_returns_none():

    assert check_carga_horaria("texto sem nada") is None


def test_check_carga_horaria_tolerance():
    text = "Carga Horária Total: 61h"
    sig = check_carga_horaria(text, expected_total=60, tolerance=2)

    assert sig is not None
    assert "Nenhuma divergência" in sig
