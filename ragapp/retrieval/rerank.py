"""Reranking with a cross-encoder. It reads the question and a passage together, so it is slower but more exact than vectors."""
import logging
import threading

from ..embeddings import load_model
from ..library import contextual_text

logger = logging.getLogger(__name__)
_models = {}
_lock = threading.Lock()


def get_reranker(config):
    """The model, or None if it cannot be loaded. The search then keeps the order of the fusion."""
    key = (config.reranker_model, config.device)
    with _lock:
        if key not in _models:
            try:
                _models[key] = load_model("CrossEncoder", config.reranker_model, config.device)
            except Exception:
                logger.exception("The reranking model failed to load")
                _models[key] = None
        return _models[key]


def rerank(model, queries, hits, contextual=True):
    """Sort by the best score over the given queries."""
    texts = [contextual_text(h.chunk) if contextual else h.chunk.text for h in hits]
    with _lock:
        scores = model.predict([(q, t) for q in queries for t in texts], show_progress_bar=False).reshape(len(queries), len(texts))
    for hit, score in zip(hits, scores.max(axis=0)):
        hit.rerank_score = float(score)
    return sorted(hits, key=lambda h: -h.rerank_score), scores
