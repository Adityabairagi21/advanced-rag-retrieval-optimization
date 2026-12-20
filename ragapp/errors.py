"""Errors whose messages are written for the person using the application."""


class RagError(Exception):
    """Base class. str(error) is safe to show to the user."""


class DocumentError(RagError):
    """The file cannot be accepted or read."""


class EmbeddingError(RagError):
    """The embedding model cannot be loaded or returned unusable vectors."""


class LLMError(RagError):
    """Ollama cannot be reached, timed out, or does not have the model."""
