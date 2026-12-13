from __future__ import annotations

import math
import random
import statistics
from collections import Counter, defaultdict
from typing import Callable, Iterable, NamedTuple, Optional, Sequence


LABELS = ("de_acordo", "parcialmente", "nao_conforme")


ABSTENTIONS = ("nao_verificavel", "sem_resposta")


PROBLEM = ("parcialmente", "nao_conforme")


class Item(NamedTuple):

    document: str
    section: str
    truth: str
    pred: str


def flatten(manual: dict, predicted: dict, *, collapse_partial: bool = False) -> list[Item]:
    def ajusta(label):
        return "nao_conforme" if collapse_partial and label == "parcialmente" else label

    items = []
    for document, sections in manual.items():
        for section, truth in sections.items():
            if truth not in LABELS:
                raise ValueError(f"Rótulo manual inválido: {document}/{section}/{truth}")
            pred = (predicted.get(document) or {}).get(section)
            if pred not in LABELS and pred not in ABSTENTIONS:
                pred = "sem_resposta"
            items.append(Item(document, section, ajusta(truth), ajusta(pred)))
    return items


def accuracy(items: Sequence[Item]) -> Optional[float]:
    if not items:
        return None
    return sum(1 for i in items if i.pred == i.truth) / len(items)


def coverage(items: Sequence[Item]) -> Optional[float]:
    if not items:
        return None
    return sum(1 for i in items if i.pred in LABELS) / len(items)


def selective_accuracy(items: Sequence[Item]) -> Optional[float]:
    answered = [i for i in items if i.pred in LABELS]
    if not answered:
        return None
    return sum(1 for i in answered if i.pred == i.truth) / len(answered)


def majority_baseline(items: Sequence[Item]) -> dict:
    if not items:
        return {"label": None, "accuracy": None}
    counts = Counter(i.truth for i in items)
    label, hits = counts.most_common(1)[0]
    return {"label": label, "accuracy": hits / len(items), "support": dict(counts)}


def cohens_kappa(items: Sequence[Item]) -> Optional[float]:
    if not items:
        return None
    categories = sorted({i.truth for i in items} | {i.pred for i in items})
    total = len(items)
    observed = sum(1 for i in items if i.pred == i.truth) / total
    truth_marginal = Counter(i.truth for i in items)
    pred_marginal = Counter(i.pred for i in items)
    expected = sum(
        (truth_marginal[c] / total) * (pred_marginal[c] / total) for c in categories
    )
    if math.isclose(expected, 1.0):
        return None
    return (observed - expected) / (1 - expected)


def problem_detection(items: Sequence[Item]) -> dict:
    tp = fp = fn = tn = 0
    for item in items:
        truth_problem = item.truth in PROBLEM
        pred_problem = item.pred in PROBLEM
        if truth_problem and pred_problem:
            tp += 1
        elif truth_problem:
            fn += 1
        elif pred_problem:
            fp += 1
        else:
            tn += 1
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = (2 * precision * recall / (precision + recall)
          if precision and recall else None)
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": precision, "recall": recall, "f1": f1}


def confusion(items: Sequence[Item]) -> dict:
    matrix: dict[str, Counter] = {label: Counter() for label in LABELS}
    for item in items:
        matrix.setdefault(item.truth, Counter())[item.pred] += 1
    return {truth: dict(counter) for truth, counter in matrix.items()}


def per_section(items: Sequence[Item]) -> dict:
    grouped: dict[str, list[Item]] = defaultdict(list)
    for item in items:
        grouped[item.section].append(item)
    return {section: {"total": len(group),
                      "hit": sum(1 for i in group if i.pred == i.truth),
                      "accuracy": accuracy(group), "coverage": coverage(group)}
            for section, group in sorted(grouped.items())}


def per_document(items: Sequence[Item]) -> dict:
    grouped: dict[str, list[Item]] = defaultdict(list)
    for item in items:
        grouped[item.document].append(item)
    return {document: {"total": len(group),
                       "hit": sum(1 for i in group if i.pred == i.truth),
                       "accuracy": accuracy(group)}
            for document, group in sorted(grouped.items())}


def bootstrap_ci(
    items: Sequence[Item],
    statistic: Callable[[Sequence[Item]], Optional[float]] = accuracy,
    *,
    unit: str = "document",
    resamples: int = 2000,
    alpha: float = 0.05,
    seed: int = 7,
) -> dict:
    if not items:
        return {"point": None, "low": None, "high": None, "std": None,
                "unit": unit, "resamples": 0}
    if unit == "document":
        clusters: dict[str, list[Item]] = defaultdict(list)
        for item in items:
            clusters[item.document].append(item)
        pool: list[list[Item]] = [clusters[k] for k in sorted(clusters)]
    elif unit == "item":
        pool = [[item] for item in items]
    else:
        raise ValueError("unit deve ser 'document' ou 'item'")

    rng = random.Random(seed)
    values = []
    for _ in range(resamples):
        sample: list[Item] = []
        for _ in range(len(pool)):
            sample.extend(pool[rng.randrange(len(pool))])
        value = statistic(sample)
        if value is not None:
            values.append(value)
    if not values:
        return {"point": statistic(items), "low": None, "high": None,
                "std": None, "unit": unit, "resamples": 0}
    values.sort()
    low = values[max(0, int((alpha / 2) * len(values)) - 1)]
    high = values[min(len(values) - 1, int((1 - alpha / 2) * len(values)))]
    return {"point": statistic(items), "low": low, "high": high,
            "std": statistics.pstdev(values) if len(values) > 1 else 0.0,
            "unit": unit, "resamples": len(values)}


def _binomial_two_sided(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n)
    return min(1.0, 2 * tail)


def minimum_one_sided_pairs(alpha: float = 0.05) -> int:
    pairs = 1
    while _binomial_two_sided(pairs, 0) >= alpha:
        pairs += 1
        if pairs > 64:
            raise ValueError("alpha pequeno demais")
    return pairs


def mcnemar(items_a: Sequence[Item], items_b: Sequence[Item]) -> dict:
    index_a = {(i.document, i.section): i for i in items_a}
    index_b = {(i.document, i.section): i for i in items_b}
    keys = sorted(set(index_a) & set(index_b))
    if not keys:
        raise ValueError("Runs sem itens em comum; comparação pareada impossível")
    b = c = both_hit = both_miss = 0
    for key in keys:
        hit_a = index_a[key].pred == index_a[key].truth
        hit_b = index_b[key].pred == index_b[key].truth
        if hit_a and hit_b:
            both_hit += 1
        elif hit_a:
            b += 1
        elif hit_b:
            c += 1
        else:
            both_miss += 1
    needed = minimum_one_sided_pairs()
    return {"paired_items": len(keys), "only_a_hit": b, "only_b_hit": c,
            "both_hit": both_hit, "both_miss": both_miss,
            "accuracy_a": (both_hit + b) / len(keys),
            "accuracy_b": (both_hit + c) / len(keys),
            "delta": (c - b) / len(keys),
            "p_value": _binomial_two_sided(b, c),
            "discordant": b + c,


            "underpowered": b + c < needed,
            "min_pairs_for_significance": needed,
            "skipped_a": len(set(index_a) - set(index_b)),
            "skipped_b": len(set(index_b) - set(index_a))}


def repeat_stability(runs: Sequence[dict]) -> dict:
    if len(runs) < 2:
        return {"repeats": len(runs), "unstable_items": None,
                "mean_modal_agreement": None}
    votes: dict[tuple[str, str], list[str]] = defaultdict(list)
    for run in runs:
        for document, sections in run.items():
            for section, label in sections.items():
                votes[(document, section)].append(label)
    agreements, unstable = [], []
    for key, labels in votes.items():
        modal = Counter(labels).most_common(1)[0][1]
        agreements.append(modal / len(labels))
        if modal < len(labels):
            unstable.append({"document": key[0], "section": key[1],
                             "labels": Counter(labels)})
    return {"repeats": len(runs), "items": len(votes),
            "unstable_items": len(unstable),
            "unstable_fraction": len(unstable) / len(votes) if votes else None,
            "mean_modal_agreement": statistics.fmean(agreements) if agreements else None,
            "examples": [{**u, "labels": dict(u["labels"])} for u in unstable[:10]]}


def majority_vote(runs: Sequence[dict]) -> dict:
    severity = {label: rank for rank, label in enumerate(LABELS)}
    votes: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for run in runs:
        for document, sections in run.items():
            for section, label in sections.items():
                votes[document][section].append(label)
    consolidated: dict[str, dict[str, str]] = {}
    for document, sections in votes.items():
        consolidated[document] = {}
        for section, labels in sections.items():
            counts = Counter(labels)
            top = max(counts.values())
            tied = [label for label, count in counts.items() if count == top]
            consolidated[document][section] = max(
                tied, key=lambda label: severity.get(label, -1))
    return consolidated


def aggregate(values: Iterable[Optional[float]]) -> dict:
    clean = [v for v in values if v is not None]
    if not clean:
        return {"n": 0, "mean": None, "stdev": None, "min": None, "max": None}
    return {"n": len(clean), "mean": statistics.fmean(clean),
            "stdev": statistics.stdev(clean) if len(clean) > 1 else 0.0,
            "min": min(clean), "max": max(clean)}


def summarize(items: Sequence[Item], *, resamples: int = 2000, seed: int = 7) -> dict:
    baseline = majority_baseline(items)
    point = accuracy(items)
    ci = bootstrap_ci(items, accuracy, resamples=resamples, seed=seed)
    naive = bootstrap_ci(items, accuracy, unit="item", resamples=resamples, seed=seed)
    return {
        "n_items": len(items),
        "n_documents": len({i.document for i in items}),
        "accuracy": point,
        "accuracy_ci_document": ci,
        "accuracy_ci_item_naive": naive,
        "coverage": coverage(items),
        "selective_accuracy": selective_accuracy(items),
        "abstentions": sum(1 for i in items if i.pred == "nao_verificavel"),
        "missing": sum(1 for i in items if i.pred == "sem_resposta"),
        "majority_baseline": baseline,
        "lift_over_baseline": (point - baseline["accuracy"]
                               if point is not None and baseline["accuracy"] is not None
                               else None),
        "beats_baseline_ci": (ci["low"] is not None and baseline["accuracy"] is not None
                              and ci["low"] > baseline["accuracy"]),
        "cohens_kappa": cohens_kappa(items),
        "problem_detection": problem_detection(items),
        "confusion": confusion(items),
        "per_section": per_section(items),
        "per_document": per_document(items),
        "observed_truth_classes": sorted({i.truth for i in items}),
    }
