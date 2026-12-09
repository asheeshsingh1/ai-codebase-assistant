from __future__ import annotations

from langchain_openai import OpenAIEmbeddings

from app.services.embeddings.base import EmbeddingProvider
from app.services.embeddings.config import EmbeddingProviderConfig
from app.services.embeddings.error_utils import classify_embedding_error
from app.services.embeddings.exceptions import (
    EmbeddingGenerationError,
    EmbeddingProviderConfigurationError,
)
from app.services.embeddings.model_registry import OPENROUTER_MODELS
from app.services.retry import retry_transient_async


class OpenRouterEmbeddingProvider(EmbeddingProvider):
    """LangChain-backed OpenRouter embedding provider."""

    BASE_URL = "https://openrouter.ai/api/v1"

    def __init__(self, config: EmbeddingProviderConfig) -> None:
        super().__init__(config)

        if not config.api_key or not config.api_key.get_secret_value().strip():
            raise EmbeddingProviderConfigurationError("OpenRouter API key is required.")

        model_info = OPENROUTER_MODELS.get(config.model)
        self._model_name = config.model
        self._dimensions = model_info.dimensions if model_info else 2048

        self.lc_embeddings = OpenAIEmbeddings(
            model=self._model_name,
            api_key=config.api_key.get_secret_value().strip(),
            base_url=self.BASE_URL,
            check_embedding_ctx_length=False,
        )

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimensions(self) -> int:
        return self._dimensions

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        try:
            vectors = await retry_transient_async(
                lambda: self.lc_embeddings.aembed_documents(texts),
                label="OpenRouter embeddings",
            )
            if len(vectors) != len(texts):
                raise EmbeddingGenerationError(
                    "OpenRouter returned an unexpected number of embeddings."
                )
            if vectors and len(vectors[0]) != self._dimensions:
                self._dimensions = len(vectors[0])
            return vectors
        except Exception as exc:
            raise classify_embedding_error("OpenRouter", exc) from exc

    async def embed_one(self, text: str) -> list[float]:
        try:
            vector = await retry_transient_async(
                lambda: self.lc_embeddings.aembed_query(text),
                label="OpenRouter embeddings",
            )
            if not vector:
                raise EmbeddingGenerationError(
                    "OpenRouter returned an empty embedding."
                )
            return vector
        except Exception as exc:
            raise classify_embedding_error("OpenRouter", exc) from exc
