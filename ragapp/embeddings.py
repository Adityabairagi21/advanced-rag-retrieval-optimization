"""Sentence Transformers embeddings, with a cache on disk. The model is loaded once, when it is first needed."""
import hashlib
import logging
import sqlite3
import threading
from functools import lru_cache
from pathlib import Path

import numpy as np

from .errors import EmbeddingError

logger = logging.getLogger(__name__)
_lock = threading.Lock()
_embedders = {}
BATCH = 64


def load_model(kind, name, device):
    """Load from this computer, or download on first use."""
    import sentence_transformers

    build = getattr(sentence_transformers, kind)
    try:
        return build(name, device=device, local_files_only=True)
    except Exception:
        logger.info("%s is not on this computer yet. Downloading it.", name)
        return build(name, device=device)


def get_embedder(config):
    key = (config.embedding_model, config.device, config.storage)
    with _lock:
        if key not in _embedders:
            _embedders[key] = Embedder(config)
        return _embedders[key]


class Embedder:
    def __init__(self, config):
        self.name = config.embedding_model
        try:
            self.model = load_model("SentenceTransformer", self.name, config.device)
        except Exception as error:
            logger.exception("The embedding model failed to load")
            raise EmbeddingError(f"The embedding model {self.name} could not be loaded. "
                                 "Check its name, and the internet connection on first use.") from error
        self.lock = threading.RLock()
        Path(config.storage).mkdir(parents=True, exist_ok=True)
        self.cache = sqlite3.connect(Path(config.storage) / "embeddings.db", check_same_thread=False)
        self.cache.execute("CREATE TABLE IF NOT EXISTS vectors (key TEXT PRIMARY KEY, vector BLOB)")
        self.computed = 0  # texts that were not in the cache
        self.question = lru_cache(512)(lambda text: self._compute([text])[0])

    def count_tokens(self, text):
        with self.lock:
            return len(self.model.tokenizer(text, add_special_tokens=False, truncation=False, verbose=False)["input_ids"])

    def _compute(self, texts):
        with self.lock:
            vectors = self.model.encode(texts, batch_size=BATCH, normalize_embeddings=True, show_progress_bar=False, convert_to_numpy=True)
        vectors = np.asarray(vectors, dtype=np.float32)
        if len(vectors) != len(texts) or not np.isfinite(vectors).all():
            raise EmbeddingError("The embedding model returned unusable vectors.")
        return vectors

    def encode(self, texts, progress=None):
        """One unit-length vector for each text. A text that was embedded before is read from the cache."""
        keys = [hashlib.sha256(f"{self.name}\0{text}".encode()).hexdigest() for text in texts]
        known = {}
        for start in range(0, len(keys), 500):
            part = keys[start:start + 500]
            with self.lock:
                known.update(self.cache.execute(f"SELECT key, vector FROM vectors WHERE key IN ({','.join('?' * len(part))})", part))
        missing = list({k: t for k, t in zip(keys, texts) if k not in known}.items())
        self.computed += len(missing)
        for start in range(0, len(missing), BATCH):
            part = missing[start:start + BATCH]
            rows = [(key, vector.tobytes()) for (key, _), vector in zip(part, self._compute([t for _, t in part]))]
            known.update(rows)
            with self.lock, self.cache:
                self.cache.executemany("INSERT OR REPLACE INTO vectors VALUES (?, ?)", rows)
            if progress:
                progress(min(start + BATCH, len(missing)), len(missing))
        return np.stack([np.frombuffer(known[k], dtype=np.float32) for k in keys])
