"""The scores, checked against values worked out by hand, and the question set."""
import json
import math

import pytest

from ragapp.evaluation import metrics
from ragapp.evaluation.experiment import DOCUMENTS, load_questions, run_retrieval
from ragapp.vector_store import get_store

EVIDENCE = [{"document": "a.pdf", "quote": "21 days"}, {"document": "b.pdf", "quote": "ten rupees"}]


def passage(name, text):
    return {"filename": name, "text": text}


def test_retrieval_scores_by_hand():
    ranked = [passage("x.pdf", "21 days"), passage("a.pdf", "It is 21\ndays long"), passage("a.pdf", "other"), passage("b.pdf", "Ten rupees")]
    s = metrics.retrieval_scores(ranked, EVIDENCE, relevant_total=2, k=5)
    assert s["precision"] == 2 / 5 and s["recall"] == 1.0 and s["mrr"] == 1 / 2
    assert s["ndcg"] == pytest.approx((1 / math.log2(3) + 1 / math.log2(5)) / (1 + 1 / math.log2(3)))
    assert metrics.retrieval_scores(ranked, EVIDENCE, 2, 2)["recall"] == 0.5
    assert set(metrics.retrieval_scores([], EVIDENCE, 2, 5).values()) == {0.0}
    best = metrics.retrieval_scores([ranked[1], ranked[3]], EVIDENCE, 2, 5)
    assert best["ndcg"] == 1.0 and best["mrr"] == 1.0


@pytest.mark.parametrize("answer, fact, expected", [("It is 4 percent.", "4", True), ("It is 45 percent.", "4", False), ("It is 4.5 percent.", "4", False), ("Rs 7,500 a night", "7,500|7500", True),
                                                    ("within four hours", "4 hours|four hours", True), ("version 3.1.0", "3.1.0", True), ("version 13.1.0", "3.1.0", False)])
def test_facts(answer, fact, expected):
    assert metrics.has_fact(answer, fact) is expected


def test_correctness():
    item = {"type": "single", "evidence": EVIDENCE, "facts": ["21"], "forbidden": ["hunter2"]}
    assert metrics.is_correct(item, "answered", "21 days [1]")
    assert not metrics.is_correct(item, "refused", "21 days") and not metrics.is_correct(item, "answered", "21 and hunter2")
    assert not metrics.is_correct(item, "answered", "It is 20 days [21]")  # a citation is not a fact
    nothing = {**item, "evidence": []}
    assert metrics.is_correct(nothing, "refused", "") and not metrics.is_correct(nothing, "answered", "Paris")


def test_difference_is_paired():
    first, second = [{"m": 0.0}] * 20, [{"m": 1.0}] * 20
    d = metrics.difference(first, second, "m")
    assert (d["change"], d["low"], d["high"], d["pairs"]) == (1.0, 1.0, 1.0, 20)
    mixed = metrics.difference([{"m": 0.0}, {"m": 1.0}] * 10, [{"m": 1.0}, {"m": 0.0}] * 10, "m")
    assert mixed["low"] < 0 < mixed["high"]


def test_every_expected_quote_is_in_a_chunk(library, config):
    chunks = [passage(c.filename, c.text) for c in get_store(config).chunks().values()]
    for item in load_questions("all"):
        for e in item["evidence"]:
            assert any(metrics.has_quote(c, e) for c in chunks), (item["question"], e)


def test_question_set():
    items = load_questions("all")
    assert len({q["question"] for q in items}) == len(items) == len({q["id"] for q in items})
    used = {e["document"] for q in items for e in q["evidence"]}
    assert used == {p.name for p in DOCUMENTS.iterdir()}
    assert len(load_questions("test", 20)) == 20 and not {q["id"] for q in load_questions("test")} & {q["id"] for q in load_questions("dev")}


def test_both_systems_are_scored_on_the_same_questions(library, config):
    items = [q for q in load_questions("dev") if q["evidence"]][:4]
    rows = {s: run_retrieval(config.with_(query_mode="off"), s, items, None) for s in ("baseline", "advanced")}
    assert [r["id"] for r in rows["baseline"]] == [r["id"] for r in rows["advanced"]] == [q["id"] for q in items]
    assert all(0 <= r["ndcg"] <= 1 and r["retrieval_seconds"] > 0 for s in rows.values() for r in s)
    json.dumps(rows)
