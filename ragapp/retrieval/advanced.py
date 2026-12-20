"""Advanced retrieval: query transformation, contextual hybrid search, fusion, reranking, and surrounding text."""
import time

from ..embeddings import get_embedder
from ..types import Retrieval
from ..vector_store import get_store
from . import hybrid, query
from .filters import Filters
from .rerank import get_reranker, rerank


def retrieve(config, question, filters=None, llm=None):
    filters, store = filters or Filters(), get_store(config)
    result = Retrieval("advanced", question, [], queries=[question])
    chunks = store.chunks()
    if not chunks:
        return result
    clock = time.perf_counter()

    def step(name):
        nonlocal clock
        now = time.perf_counter()
        result.steps[name] = now - clock
        clock = now

    if llm and (config.query_mode == "always" or config.query_mode == "auto" and query.needs_transformation(question)):
        result.kind, extra = query.transform(llm, question)
        if extra is None:
            result.notes.append("The language model was not available, so only the original question was searched.")
        result.queries += extra or []
        step("Query transformation")
    queries = [(question, 1.0)] + [(q, 0.5) for q in result.queries[1:]]
    ranked = hybrid.search(config, store, get_embedder(config), queries, filters)
    step("Hybrid search" if config.hybrid else "Vector search")

    if config.rerank and ranked:
        model = get_reranker(config)
        if model is None:
            result.notes.append("The reranking model is not available, so the order of the hybrid search was used.")
        else:
            # A question with several parts is scored part by part, so that no part is lost.
            parts = result.queries if result.kind != "simple" else [question]
            pool, rest = ranked[:config.rerank_pool], ranked[config.rerank_pool:]
            pool, scores = rerank(model, parts, pool, config.contextual)
            ranked = (_cover(pool, scores, ranked, config.top_k) if len(parts) > 1 else pool) + rest
        step("Reranking")
    result.candidates = ranked
    result.hits = _different(ranked)[:config.top_k]
    for hit in result.hits:
        hit.context = _surroundings(chunks, hit.chunk, config.neighbours)
    step("Context")
    return result


def _cover(pool, scores, original, top_k):
    """Put the best passage of every part first, then the rest by score."""
    first = []
    for row in scores:
        best = original[int(row.argmax())]
        if best not in first:
            first.append(best)
    first = sorted(first[:top_k], key=lambda h: -h.rerank_score)
    return first + [h for h in pool if h not in first]


def _different(hits):
    """Leave out passages with exactly the same text as a better one."""
    seen, kept = set(), []
    for hit in hits:
        key = " ".join(hit.chunk.text.lower().split())
        if key not in seen:
            seen.add(key)
            kept.append(hit)
    return kept


def _surroundings(chunks, chunk, count):
    """Add the chunks before and after, from the same page and section. The citation still points to the passage itself."""
    parts = [chunk.text]
    for direction in (-1, 1):
        for step in range(1, count + 1):
            other = chunks.get(f"{chunk.document_id}:{chunk.index + direction * step}")
            if not other or (other.page, other.section) != (chunk.page, chunk.section):
                break
            parts.insert(0, other.text) if direction < 0 else parts.append(other.text)
    text = parts[0]
    for part in parts[1:]:
        text = _join(text, part)
    return text


def _join(left, right):
    """Join two chunks without repeating their overlap."""
    for size in range(min(len(left), len(right)), 14, -1):
        if left.endswith(right[:size]):
            return left + right[size:]
    return f"{left}\n{right}"
