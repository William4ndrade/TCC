import pytest

from utils.eval_metrics import (
    Item,
    accuracy,
    aggregate,
    bootstrap_ci,
    cohens_kappa,
    coverage,
    flatten,
    majority_baseline,
    majority_vote,
    mcnemar,
    minimum_one_sided_pairs,
    problem_detection,
    repeat_stability,
    selective_accuracy,
    summarize,
)


def make(document, section, truth, pred):
    return Item(document, section, truth, pred)


def test_flatten_conta_secao_sem_predicao_como_sem_resposta():
    manual = {"D": {"ementa": "de_acordo", "avaliacao": "parcialmente"}}
    items = flatten(manual, {"D": {"ementa": "de_acordo"}})
    assert len(items) == 2
    assert {i.pred for i in items} == {"de_acordo", "sem_resposta"}

    assert accuracy(items) == 0.5


def test_flatten_conta_documento_totalmente_ausente():
    manual = {"A": {"ementa": "de_acordo"}, "B": {"ementa": "de_acordo"}}
    items = flatten(manual, {"A": {"ementa": "de_acordo"}})
    assert accuracy(items) == 0.5


def test_flatten_preserva_abstencao_como_categoria_propria():
    manual = {"D": {"ementa": "de_acordo"}}
    items = flatten(manual, {"D": {"ementa": "nao_verificavel"}})
    assert items[0].pred == "nao_verificavel"
    assert coverage(items) == 0.0
    assert selective_accuracy(items) is None


def test_flatten_rejeita_rotulo_manual_invalido():
    with pytest.raises(ValueError):
        flatten({"D": {"ementa": "talvez"}}, {})


def test_majority_baseline_usa_classe_manual_mais_frequente():
    items = [make("A", str(i), "de_acordo", "de_acordo") for i in range(6)]
    items += [make("A", f"x{i}", "parcialmente", "parcialmente") for i in range(3)]
    baseline = majority_baseline(items)
    assert baseline["label"] == "de_acordo"
    assert baseline["accuracy"] == pytest.approx(6 / 9)


def test_kappa_zero_quando_sistema_so_repete_a_classe_majoritaria():

    items = [make("A", str(i), "de_acordo", "de_acordo") for i in range(6)]
    items += [make("A", f"x{i}", "parcialmente", "de_acordo") for i in range(3)]
    assert accuracy(items) == pytest.approx(6 / 9)
    assert cohens_kappa(items) == pytest.approx(0.0, abs=1e-9)


def test_kappa_um_quando_concordancia_perfeita():
    items = [make("A", "a", "de_acordo", "de_acordo"),
             make("A", "b", "parcialmente", "parcialmente")]
    assert cohens_kappa(items) == pytest.approx(1.0)


def test_kappa_negativo_quando_pior_que_o_acaso():
    items = [make("A", "a", "de_acordo", "parcialmente"),
             make("A", "b", "parcialmente", "de_acordo")]
    assert cohens_kappa(items) < 0


def test_problem_detection_trata_abstencao_como_alerta_nao_emitido():
    items = [make("A", "a", "parcialmente", "nao_verificavel"),
             make("A", "b", "parcialmente", "parcialmente"),
             make("A", "c", "de_acordo", "de_acordo")]
    detection = problem_detection(items)
    assert detection["tp"] == 1 and detection["fn"] == 1 and detection["fp"] == 0
    assert detection["recall"] == pytest.approx(0.5)
    assert detection["precision"] == pytest.approx(1.0)


def test_problem_detection_agrupa_parcialmente_e_nao_conforme():
    items = [make("A", "a", "nao_conforme", "parcialmente")]
    assert problem_detection(items)["tp"] == 1


def test_bootstrap_por_documento_e_mais_largo_que_por_item():


    items = []
    for doc in range(6):
        for section in range(8):
            correct = doc < 4
            items.append(make(f"D{doc}", f"s{section}", "de_acordo",
                              "de_acordo" if correct else "parcialmente"))
    by_document = bootstrap_ci(items, resamples=400, seed=1)
    by_item = bootstrap_ci(items, resamples=400, seed=1, unit="item")
    assert by_document["point"] == pytest.approx(4 / 6)
    assert by_document["high"] - by_document["low"] > by_item["high"] - by_item["low"]


def test_bootstrap_e_deterministico_com_a_mesma_seed():
    items = [make(f"D{i}", "a", "de_acordo", "de_acordo" if i % 2 else "parcialmente")
             for i in range(8)]
    assert bootstrap_ci(items, resamples=200, seed=3) == bootstrap_ci(items, resamples=200, seed=3)


def test_bootstrap_rejeita_unidade_desconhecida():
    with pytest.raises(ValueError):
        bootstrap_ci([make("A", "a", "de_acordo", "de_acordo")], unit="secao")


def test_mcnemar_ignora_itens_em_que_ambos_acertam():
    base = [make("A", f"s{i}", "de_acordo", "de_acordo") for i in range(50)]
    a = base + [make("A", "x", "parcialmente", "parcialmente")]
    b = base + [make("A", "x", "parcialmente", "de_acordo")]
    test = mcnemar(a, b)
    assert test["both_hit"] == 50
    assert test["only_a_hit"] == 1 and test["only_b_hit"] == 0

    assert test["p_value"] == pytest.approx(1.0)


def test_mcnemar_sem_discordancia_da_p_igual_a_um():
    items = [make("A", "a", "de_acordo", "de_acordo")]
    assert mcnemar(items, items)["p_value"] == 1.0


def test_mcnemar_detecta_diferenca_consistente():
    a = [make(f"D{i}", "s", "parcialmente", "de_acordo") for i in range(10)]
    b = [make(f"D{i}", "s", "parcialmente", "parcialmente") for i in range(10)]
    test = mcnemar(a, b)
    assert test["only_b_hit"] == 10 and test["p_value"] < 0.01
    assert test["delta"] == pytest.approx(1.0)


def test_mcnemar_exige_itens_em_comum():
    with pytest.raises(ValueError):
        mcnemar([make("A", "a", "de_acordo", "de_acordo")],
                [make("B", "b", "de_acordo", "de_acordo")])


def test_poder_do_teste_com_poucos_pares_discordantes():


    a = [make(f"D{i}", "s", "parcialmente", "de_acordo") for i in range(5)]
    b = [make(f"D{i}", "s", "parcialmente", "parcialmente") for i in range(5)]
    test = mcnemar(a, b)
    assert test["p_value"] == pytest.approx(0.0625)
    assert test["underpowered"] is True


def test_minimum_one_sided_pairs():
    assert minimum_one_sided_pairs() == 6
    assert minimum_one_sided_pairs(alpha=0.01) == 8


def test_repeat_stability_localiza_o_item_instavel():
    runs = [{"D": {"ementa": "de_acordo", "avaliacao": "parcialmente"}},
            {"D": {"ementa": "de_acordo", "avaliacao": "de_acordo"}}]
    stability = repeat_stability(runs)
    assert stability["unstable_items"] == 1
    assert stability["examples"][0]["section"] == "avaliacao"
    assert stability["mean_modal_agreement"] == pytest.approx(0.75)


def test_repeat_stability_exige_pelo_menos_duas_execucoes():
    assert repeat_stability([{"D": {"ementa": "de_acordo"}}])["unstable_items"] is None


def test_majority_vote_desempata_pelo_rotulo_mais_severo():
    runs = [{"D": {"ementa": "de_acordo"}}, {"D": {"ementa": "parcialmente"}}]
    assert majority_vote(runs)["D"]["ementa"] == "parcialmente"


def test_majority_vote_segue_a_maioria_quando_existe():
    runs = [{"D": {"ementa": "de_acordo"}}, {"D": {"ementa": "de_acordo"}},
            {"D": {"ementa": "parcialmente"}}]
    assert majority_vote(runs)["D"]["ementa"] == "de_acordo"


def test_aggregate_ignora_metricas_nao_estimaveis():
    assert aggregate([0.5, None, 0.7])["n"] == 2
    assert aggregate([None])["mean"] is None


def test_summarize_sinaliza_quando_nao_supera_o_piso():
    manual = {f"D{d}": {f"s{s}": "de_acordo" for s in range(8)} for d in range(9)}
    for document in list(manual)[:3]:
        manual[document]["s0"] = "parcialmente"
    predicted = {d: {s: "de_acordo" for s in sections} for d, sections in manual.items()}
    summary = summarize(flatten(manual, predicted), resamples=200)
    assert summary["lift_over_baseline"] == pytest.approx(0.0)
    assert summary["beats_baseline_ci"] is False
    assert summary["problem_detection"]["recall"] == 0.0
    assert summary["observed_truth_classes"] == ["de_acordo", "parcialmente"]


def test_collapse_partial_funde_parcialmente_em_nao_conforme():


    manual = {"D": {"ementa": "parcialmente", "objetivos": "de_acordo"}}
    pred = {"D": {"ementa": "nao_conforme", "objetivos": "de_acordo"}}
    assert accuracy(flatten(manual, pred)) == 0.5
    assert accuracy(flatten(manual, pred, collapse_partial=True)) == 1.0


def test_collapse_partial_nao_mexe_em_abstencao():
    manual = {"D": {"ementa": "parcialmente"}}
    itens = flatten(manual, {"D": {"ementa": "nao_verificavel"}}, collapse_partial=True)
    assert itens[0].truth == "nao_conforme"
    assert itens[0].pred == "nao_verificavel"
