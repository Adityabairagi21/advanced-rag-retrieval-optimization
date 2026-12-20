"""The baseline: conventional RAG. One vector search, the best K chunks, nothing else. Kept unchanged for the experiments."""
import time

from ..embeddings import get_embedder
from ..types import Hit, Retrieval
from ..vector_store import get_store
from .filters import Filters


def retrieve(config, question, filters=None):
    store, result = get_store(config), Retrieval("baseline", question, [], queries=[question])
    chunks = store.chunks()
    started = time.perf_counter()
    if chunks:
        vector = get_embedder(config).question(question)
        found = store.search("baseline", vector, config.top_k, (filters or Filters()).where(chunks.values()))
        result.hits = [Hit(chunks[i], similarity=s, dense_rank=n, context=chunks[i].text) for n, (i, s) in enumerate(found, 1) if i in chunks]
    result.candidates = result.hits
    result.steps["Vector search"] = time.perf_counter() - started
    return result
