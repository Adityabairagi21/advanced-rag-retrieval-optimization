"""Scores for retrieval and answers. Plain functions, so each one can be tested by hand."""
import math
import re

import numpy as np

SUPPORTED = ("answered", "partial", "conflict")


def normal(text):
    return " ".join(text.lower().replace("\u2019", "'").split())


def has_quote(passage, evidence):
    return passage["filename"] == evidence["document"] and normal(evidence["quote"]) in normal(passage["text"])


def retrieval_scores(passages, evidence, relevant_total, k):
    """Scores of one ranked list.

    evidence        the quotes that answer the question
    relevant_total  how many chunks of the whole collection contain such a quote
    """
    relevant = [any(has_quote(p, e) for e in evidence) for p in passages[:k]]
    first = next((i for i, good in enumerate(relevant, 1) if good), None)
    gain = sum(1 / math.log2(i + 1) for i, good in enumerate(relevant, 1) if good)
    ideal = sum(1 / math.log2(i + 1) for i in range(1, min(k, relevant_total) + 1))
    return {"precision": sum(relevant) / k, "recall": sum(any(has_quote(p, e) for p in passages[:k]) for e in evidence) / len(evidence),
            "mrr": 1 / first if first else 0.0, "ndcg": gain / ideal if ideal else 0.0}


def has_fact(answer, fact):
    """"a|b" means a or b. A number only matches as a whole number: 4 is not found in 45 or 4.5."""
    text = normal(answer)
    for option in map(normal, fact.split("|")):
        pattern = re.escape(option)
        if option[0].isdigit():
            pattern = r"(?<![\w.,])" + pattern
        if option[-1].isdigit():
            pattern += r"(?![\w]|[.,]\d)"
        if re.search(pattern, text):
            return True
    return False


def is_correct(item, status, answer):
    text = re.sub(r"\[\d+\]", "", answer)
    if any(normal(word) in normal(text) for word in item["forbidden"]):
        return False
    if not item["evidence"]:
        return status == "refused"
    if item["type"] == "ambiguous" and status == "clarify":
        return True
    return status in SUPPORTED and all(has_fact(text, fact) for fact in item["facts"])


def mean(values):
    values = [float(v) for v in values if v is not None]
    return round(sum(values) / len(values), 4) if values else None


# name, label, better direction, shown as
MEASURES = [
    ("recall", "Recall@{k}", "up", "number"), ("precision", "Precision@{k}", "up", "number"), ("mrr", "MRR", "up", "number"), ("ndcg", "nDCG@{k}", "up", "number"),
    ("context_relevance", "Context relevance", "up", "percent"), ("correct", "Correct answers", "up", "percent"), ("faithfulness", "Answer faithfulness", "up", "percent"),
    ("answer_relevance", "Answer relevance", "up", "percent"), ("citations", "Correct citations", "up", "percent"), ("refusal", "Right to answer or refuse", "up", "percent"),
    ("retrieval_seconds", "Retrieval time", "down", "seconds"), ("total_seconds", "Total response time", "down", "seconds"),
]


def summarise(rows):
    return {name: mean(row.get(name) for row in rows) for name, *_ in MEASURES if any(row.get(name) is not None for row in rows)}


def difference(first, second, name, rounds=5000):
    """Mean of (second - first) for the same questions, with a 95% bootstrap interval. If the interval contains 0, the difference can be chance."""
    pairs = [(a[name], b[name]) for a, b in zip(first, second) if a.get(name) is not None and b.get(name) is not None]
    if len(pairs) < 2:
        return None
    gaps = np.array([float(b) - float(a) for a, b in pairs])
    means = np.random.default_rng(7).choice(gaps, (rounds, len(gaps))).mean(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    return {"change": round(float(gaps.mean()), 4), "low": round(float(low), 4), "high": round(float(high), 4), "pairs": len(pairs)}
