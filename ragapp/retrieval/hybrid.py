"""Hybrid search: vectors find the meaning, BM25 finds exact words. Reciprocal Rank Fusion joins the two lists."""
import threading

from ..library import contextual_text
from ..types import Chunk, Hit
from .keyword import KeywordIndex

_indexes = {}
_lock = threading.Lock()


class _Entry:
    """What the keyword index reads for one chunk."""

    def __init__(self, chunk: Chunk, contextual):
        self.chunk, self.section = chunk, ""
        self.text = contextual_text(chunk) if contextual else chunk.text


def keyword_index(store, contextual):
    """The index is built once and again only when the documents change."""
    with _lock:
        key = (id(store), contextual)
        if key not in _indexes or _indexes[key][0] != store.version:
            version = store.version
            _indexes[key] = (version, KeywordIndex([_Entry(c, contextual) for c in store.chunks().values()]))
        return _indexes[key][1]


def fuse(lists, k=60):
    """Reciprocal Rank Fusion. lists: [(weight, [id, id, ...])]. Returns {id: score}, best first."""
    scores = {}
    for weight, ids in lists:
        for rank, i in enumerate(ids, 1):
            scores[i] = scores.get(i, 0.0) + weight / (k + rank)
    return dict(sorted(scores.items(), key=lambda item: -item[1]))


def search(config, store, embedder, queries, filters):
    """queries: [(text, weight)]; the first one is the question itself. Returns hits in fused order."""
    chunks = store.chunks()
    where, kind = filters.where(chunks.values()), "contextual" if config.contextual else "baseline"
    hits, lists = {}, []
    for position, (text, weight) in enumerate(queries):
        if config.dense_weight or not config.hybrid:
            dense = store.search(kind, embedder.question(text), config.candidates, where)
            lists.append((weight * (config.dense_weight if config.hybrid else 1), [i for i, _ in dense]))
            for rank, (i, similarity) in enumerate(dense, 1):
                hit = hits.setdefault(i, Hit(chunks[i]))
                if position == 0:
                    hit.similarity, hit.dense_rank = similarity, rank
        if config.hybrid and config.keyword_weight:
            index = keyword_index(store, config.contextual)
            limit = len(chunks) if filters else config.candidates
            words = [(e.chunk.id, score) for e, score, _ in index.search(text, limit) if filters.matches(e.chunk)][:config.candidates]
            lists.append((weight * config.keyword_weight, [i for i, _ in words]))
            for rank, (i, score) in enumerate(words, 1):
                hit = hits.setdefault(i, Hit(chunks[i]))
                if position == 0:
                    hit.keyword_score, hit.keyword_rank = score, rank
    result = []
    for rank, (i, score) in enumerate(fuse(lists, config.rrf_k).items(), 1):
        hits[i].fusion_score, hits[i].rank_before = score, rank
        result.append(hits[i])
    return result
