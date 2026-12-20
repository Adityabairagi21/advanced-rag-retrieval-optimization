"""All settings in one place. Defaults come from environment variables (RAG_...) or a .env file."""
import os
from dataclasses import dataclass, fields, replace
from pathlib import Path

from dotenv import load_dotenv

BASE = Path(__file__).resolve().parent.parent
load_dotenv(BASE / ".env")
QUERY_MODES = ("off", "auto", "always")


@dataclass(frozen=True)
class Config:
    storage: str = str(BASE / "storage")
    # Language model
    ollama_url: str = "http://127.0.0.1:11434"
    llm_model: str = "qwen3:4b-instruct-2507-q4_K_M"
    temperature: float = 0.0
    num_ctx: int = 8192
    max_answer_tokens: int = 600
    llm_timeout: int = 120
    verify_answers: bool = True
    # Models for search
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L6-v2"
    device: str = "cpu"
    # Chunks, in tokens. all-MiniLM-L6-v2 reads at most 256 tokens, so longer chunks would be cut off.
    chunk_size: int = 200
    chunk_overlap: int = 40
    # Retrieval, both systems
    top_k: int = 5
    # Advanced retrieval
    contextual: bool = True
    hybrid: bool = True
    dense_weight: float = 1.0
    keyword_weight: float = 1.0
    rrf_k: int = 60
    candidates: int = 30
    rerank: bool = True
    rerank_pool: int = 20
    query_mode: str = "auto"
    neighbours: int = 1
    # OCR
    ocr: bool = True
    ocr_language: str = "eng"
    tessdata: str = str(BASE / "tessdata")
    ocr_dpi: int = 200

    def __post_init__(self):
        wrong = []
        if not 50 <= self.chunk_size <= 240:
            wrong.append("chunk_size must be between 50 and 240")
        if not 0 <= self.chunk_overlap <= self.chunk_size // 2:
            wrong.append("chunk_overlap must be between 0 and half of chunk_size")
        if not 1 <= self.top_k <= 20:
            wrong.append("top_k must be between 1 and 20")
        if min(self.dense_weight, self.keyword_weight) < 0 or self.dense_weight + self.keyword_weight == 0:
            wrong.append("the search weights cannot be negative or both zero")
        if self.query_mode not in QUERY_MODES:
            wrong.append(f"query_mode must be one of {', '.join(QUERY_MODES)}")
        if wrong:
            raise ValueError("; ".join(wrong))

    def with_(self, **changes):
        return replace(self, **changes)

    @classmethod
    def from_env(cls, env=None):
        env, values = os.environ if env is None else env, {}
        for f in fields(cls):
            raw = env.get(f"RAG_{f.name.upper()}", "").strip()
            if raw:
                kind = type(f.default)
                values[f.name] = raw.lower() in ("1", "true", "yes", "on") if kind is bool else kind(raw)
        return cls(**values)


# Settings that a person can change in the application.
USER_SETTINGS = ("llm_model", "temperature", "verify_answers", "top_k", "contextual", "hybrid", "dense_weight", "keyword_weight",
                 "candidates", "rerank", "rerank_pool", "query_mode", "neighbours")
