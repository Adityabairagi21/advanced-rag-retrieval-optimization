"""Client for a local Ollama server."""
import json
import logging

import httpx

from ..errors import LLMError

logger = logging.getLogger(__name__)


class OllamaClient:
    def __init__(self, config, transport=None):
        self.config = config
        timeout = httpx.Timeout(config.llm_timeout, connect=5)
        self.http = httpx.Client(base_url=config.ollama_url, timeout=timeout, transport=transport, trust_env=False)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.http.close()

    def _body(self, messages, limit, stream, schema=None):
        body = {
            "model": self.config.llm_model, "messages": messages, "stream": stream, "keep_alive": "30m",
            "options": {"temperature": self.config.temperature, "num_ctx": self.config.num_ctx,
                        "num_predict": limit, "seed": 7},
        }
        if schema:
            body["format"] = schema
        return body

    def stream(self, messages, limit=None):
        """Yield the answer piece by piece."""
        body = self._body(messages, limit or self.config.max_answer_tokens, True)
        try:
            with self.http.stream("POST", "/api/chat", json=body) as response:
                if response.status_code != 200:
                    response.read()
                    raise self._status_error(response)
                for line in response.iter_lines():
                    if not line:
                        continue
                    part = json.loads(line)
                    if part.get("error"):
                        logger.error("Ollama error: %s", part["error"])
                        raise LLMError("The language model stopped with an error. Try again.")
                    text = part.get("message", {}).get("content", "")
                    if text:
                        yield text
        except (httpx.HTTPError, json.JSONDecodeError) as error:
            raise self._connection_error(error) from error

    def complete(self, messages, limit=200, schema=None):
        """Return a whole answer at once. `schema` makes the model return matching JSON."""
        try:
            response = self.http.post("/api/chat", json=self._body(messages, limit, False, schema))
            if response.status_code != 200:
                raise self._status_error(response)
            return response.json()["message"]["content"]
        except (httpx.HTTPError, ValueError, KeyError) as error:
            raise self._connection_error(error) from error

    def models(self):
        """Names of the installed models."""
        try:
            response = self.http.get("/api/tags", timeout=3)
            response.raise_for_status()
            return sorted(m["name"] for m in response.json().get("models", []))
        except (httpx.HTTPError, ValueError, KeyError) as error:
            raise self._connection_error(error) from error

    def has_model(self, installed):
        name = self.config.llm_model
        return name in installed or f"{name}:latest" in installed

    def _status_error(self, response):
        logger.error("Ollama returned %s: %s", response.status_code, response.text[:300])
        if response.status_code == 404:
            name = self.config.llm_model
            return LLMError(f"The model {name} is not installed. Run: ollama pull {name}")
        return LLMError("The language model returned an error. Try again.")

    @staticmethod
    def _connection_error(error):
        logger.error("Ollama request failed: %r", error)
        if isinstance(error, httpx.ConnectError | httpx.ConnectTimeout):
            return LLMError("Ollama is not running. Start Ollama and ask again.")
        if isinstance(error, httpx.TimeoutException):
            return LLMError("The language model took too long to answer. Try again.")
        return LLMError("The connection to the language model was lost. Try again.")
