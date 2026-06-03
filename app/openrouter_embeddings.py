"""OpenRouter embeddings API client."""

from __future__ import annotations

from typing import Any

import requests

from app.config import settings

OPENROUTER_EMBEDDINGS_URL = "https://openrouter.ai/api/v1/embeddings"


class OpenRouterEmbeddingError(RuntimeError):
    """Raised when an OpenRouter embeddings request fails."""


class OpenRouterEmbeddingClient:
    """Batch text embeddings via OpenRouter's /v1/embeddings endpoint."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: int | None = None,
        batch_size: int | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else settings.openrouter_api_key
        self.model = model if model is not None else settings.embedding_model
        self.timeout_seconds = (
            timeout_seconds
            if timeout_seconds is not None
            else settings.openrouter_embeddings_timeout_seconds
        )
        self.batch_size = (
            batch_size if batch_size is not None else settings.embedding_batch_size
        )

        if not self.api_key:
            raise OpenRouterEmbeddingError(
                "OPENROUTER_API_KEY environment variable is required for embeddings"
            )
        if not self.model:
            raise OpenRouterEmbeddingError(
                "EMBEDDING_MODEL environment variable is required for embeddings"
            )

    def encode(self, texts: list[str]) -> list[list[float]]:
        """Return raw embedding vectors for each input text (not normalized)."""

        if not texts:
            return []

        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = texts[start : start + self.batch_size]
            vectors.extend(self._encode_batch(batch))
        return vectors

    def _encode_batch(self, texts: list[str]) -> list[list[float]]:
        payload: dict[str, Any] = {
            "model": self.model,
            "input": texts if len(texts) > 1 else texts[0],
            "encoding_format": "float",
        }

        try:
            response = requests.post(
                OPENROUTER_EMBEDDINGS_URL,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=self.timeout_seconds,
            )
        except requests.RequestException as exc:
            raise OpenRouterEmbeddingError(
                f"OpenRouter embeddings request failed: {exc}"
            ) from exc

        if response.status_code >= 400:
            raise OpenRouterEmbeddingError(
                f"OpenRouter embeddings API returned HTTP {response.status_code}: "
                f"{response.text}"
            )

        try:
            response_data = response.json()
            items = response_data["data"]
        except (KeyError, TypeError, ValueError) as exc:
            raise OpenRouterEmbeddingError(
                f"OpenRouter embeddings returned an invalid response: {response.text}"
            ) from exc

        if len(items) != len(texts):
            raise OpenRouterEmbeddingError(
                "OpenRouter embeddings response count does not match input count "
                f"({len(items)} != {len(texts)})"
            )

        ordered: list[list[float] | None] = [None] * len(texts)
        for position, item in enumerate(items):
            try:
                embedding = item["embedding"]
                index = int(item.get("index", position))
            except (KeyError, TypeError, ValueError) as exc:
                raise OpenRouterEmbeddingError(
                    f"OpenRouter embeddings item is malformed: {item}"
                ) from exc

            if not isinstance(embedding, list):
                raise OpenRouterEmbeddingError(
                    "OpenRouter embeddings returned a non-float embedding payload"
                )

            if index < 0 or index >= len(texts):
                raise OpenRouterEmbeddingError(
                    f"OpenRouter embeddings returned an out-of-range index: {index}"
                )
            ordered[index] = [float(value) for value in embedding]

        if any(vector is None for vector in ordered):
            raise OpenRouterEmbeddingError(
                "OpenRouter embeddings response is missing one or more vectors"
            )
        return ordered  # type: ignore[return-value]
