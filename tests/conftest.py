"""The tests use the real embedding and reranking models and a real ChromaDB in a temporary folder.

Only the language model is replaced by a scripted one, so the tests are fast and give the same result every time.
"""
import pytest

from ragapp.config import BASE, Config
from ragapp.library import Library

SAMPLES = BASE / "data" / "sample_documents"


class FakeLLM:
    """Plays back prepared replies and remembers what it was asked."""

    def __init__(self, reply="STATUS: NOT_FOUND\nNothing.", transform=None, supported=True):
        self.reply, self.transform, self.supported, self.prompts, self.calls = reply, transform, supported, [], []

    def stream(self, messages, limit=None):
        self.prompts.append(messages)
        yield from (self.reply[i:i + 7] for i in range(0, len(self.reply), 7))

    def complete(self, messages, limit=200, schema=None):
        from ragapp.errors import LLMError

        self.calls.append(messages)
        properties = (schema or {}).get("properties", {})
        if "queries" in properties:
            if self.transform is None:
                raise LLMError("offline")
            return self.transform
        if "quotes" in properties:
            return '{"quotes": []}'
        if "supported" in properties:
            return '{"supported": %s}' % str(self.supported).lower()
        return "How long is the warranty of the F40?"


@pytest.fixture(scope="session")
def config(tmp_path_factory):
    return Config(storage=str(tmp_path_factory.mktemp("storage")))


@pytest.fixture(scope="session")
def library(config):
    """All sample documents, indexed once. Tests must not change it."""
    library = Library(config)
    for path in sorted(SAMPLES.iterdir()):
        document, _ = library.add(path.name, path.read_bytes())
        assert document["status"] == "ready", f"{path.name}: {document['message']}"
    return library


@pytest.fixture
def empty(tmp_path):
    return Library(Config(storage=str(tmp_path / "storage")))


@pytest.fixture
def llm():
    return FakeLLM
