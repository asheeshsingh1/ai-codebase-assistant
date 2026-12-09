from __future__ import annotations

from langchain_openai import OpenAIEmbeddings

from app.services.embeddings.base import EmbeddingProvider
from app.services.embeddings.config import EmbeddingProviderConfig
from app.services.embeddings.error_utils import classify_embedding_error
from app.services.embeddings.exceptions import (
    EmbeddingGenerationError,
    EmbeddingProviderConfigurationError,
)
from app.services.embeddings.model_registry import OPENAI_MODELS
from app.services.retry import retry_transient_async


class OpenAIEmbeddingProvider(EmbeddingProvider):
    """LangChain-backed OpenAI embedding provider."""

    def __init__(self, config: EmbeddingProviderConfig) -> None:
        super().__init__(config)

        if not config.api_key or not config.api_key.get_secret_value().strip():
            raise EmbeddingProviderConfigurationError("OpenAI API key is required.")

        model_info = OPENAI_MODELS.get(config.model)
        if not model_info:
            raise EmbeddingProviderConfigurationError(
                f"Unsupported OpenAI embedding model: {config.model}"
            )

        self._model = model_info
        self.lc_embeddings = OpenAIEmbeddings(
            model=self._model.name,
            api_key=config.api_key.get_secret_value().strip(),
        )

    @property
    def model_name(self) -> str:
        return self._model.name

    @property
    def dimensions(self) -> int:
        return self._model.dimensions

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        try:
            vectors = await retry_transient_async(
                lambda: self.lc_embeddings.aembed_documents(texts),
                label="OpenAI embeddings",
            )
            if len(vectors) != len(texts):
                raise EmbeddingGenerationError(
                    "OpenAI returned an unexpected number of embeddings."
                )
            return vectors
        except Exception as exc:
            raise classify_embedding_error("OpenAI", exc) from exc

    async def embed_one(self, text: str) -> list[float]:
        try:
            return await retry_transient_async(
                lambda: self.lc_embeddings.aembed_query(text),
                label="OpenAI embeddings",
            )
        except Exception as exc:
            raise classify_embedding_error("OpenAI", exc) from exc
