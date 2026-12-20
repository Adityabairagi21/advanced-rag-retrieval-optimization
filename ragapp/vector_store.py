"""Persistent ChromaDB storage.

Two collections hold the same chunks:
  baseline    the vector of the chunk text
  contextual  the vector of the document name, the section and the chunk text
"""
import re
import threading
from pathlib import Path

import chromadb
import numpy as np
from chromadb.config import Settings

from .types import Chunk

KINDS = ("baseline", "contextual")
_stores = {}
_lock = threading.Lock()


def get_store(config):
    key = (config.storage, config.embedding_model)
    with _lock:
        if key not in _stores:
            _stores[key] = VectorStore(config)
        return _stores[key]


class VectorStore:
    def __init__(self, config):
        folder = Path(config.storage) / "chroma"
        folder.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(str(folder), Settings(anonymized_telemetry=False))
        model = re.sub(r"[^a-z0-9]+", "-", config.embedding_model.lower().split("/")[-1]).strip("-")[:40]
        self.collections = {kind: self.client.get_or_create_collection(f"{kind}-{model}", metadata={"hnsw:space": "cosine"}, embedding_function=None)
                            for kind in KINDS}
        self.lock = threading.Lock()
        self.version = 0  # changes on every write, so caches know when to rebuild
        self._cache = None

    def add(self, chunks, vectors):
        """Replace a document. vectors: {"baseline": array, "contextual": array}"""
        ids = [c.id for c in chunks]
        meta = [{"document_id": c.document_id, "chunk": c.index, "page": c.page or 0, "section": c.section, "kind": c.kind, "filename": c.filename,
                 "file_type": c.file_type, "title": c.title, "author": c.author, "day": int(c.date.replace("-", "") or 0), "uploaded": c.uploaded}
                for c in chunks]
        with self.lock:
            for kind, collection in self.collections.items():
                collection.delete(where={"document_id": chunks[0].document_id})
                for start in range(0, len(ids), 500):
                    part = slice(start, start + 500)
                    collection.upsert(ids=ids[part], documents=[c.text for c in chunks[part]], metadatas=meta[part],
                                      embeddings=np.asarray(vectors[kind][part]))
            self.version += 1

    def delete(self, document_id):
        with self.lock:
            for collection in self.collections.values():
                collection.delete(where={"document_id": document_id})
            self.version += 1

    def search(self, kind, vector, limit, where=None):
        """[(chunk id, cosine similarity)], best first."""
        found = self.collections[kind].query(query_embeddings=[np.asarray(vector)], n_results=limit, where=where, include=["distances"])
        return [(i, 1 - float(d)) for i, d in zip(found["ids"][0], found["distances"][0])]

    def chunks(self):
        """Every chunk, as {id: chunk}, in document order. Kept in memory until something changes."""
        cached = self._cache
        if cached and cached[0] == self.version:
            return cached[1]
        version, result, collection = self.version, {}, self.collections["baseline"]
        for start in range(0, collection.count(), 5000):
            found = collection.get(include=["documents", "metadatas"], limit=5000, offset=start)
            for text, m in zip(found["documents"], found["metadatas"]):
                day = str(m["day"]) if m["day"] else ""
                chunk = Chunk(m["document_id"], m["chunk"], text, m["page"] or None, m["section"], m["kind"], m["filename"], m["file_type"],
                              m["title"], m["author"], f"{day[:4]}-{day[4:6]}-{day[6:]}" if day else "", m["uploaded"])
                result[chunk.id] = chunk
        result = dict(sorted(result.items(), key=lambda item: (item[1].filename, item[1].document_id, item[1].index)))
        self._cache = (version, result)
        return result
