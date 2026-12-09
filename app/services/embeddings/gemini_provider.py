from __future__ import annotations

from langchain_google_genai import GoogleGenerativeAIEmbeddings

from app.services.embeddings.base import EmbeddingProvider
from app.services.embeddings.config import EmbeddingProviderConfig
from app.services.embeddings.error_utils import classify_embedding_error
from app.services.embeddings.exceptions import (
    EmbeddingGenerationError,
    EmbeddingProviderConfigurationError,
)
from app.services.embeddings.model_registry import GEMINI_MODELS
from app.services.retry import retry_transient_async


class GeminiEmbeddingProvider(EmbeddingProvider):
    """LangChain-backed Google Gemini embedding provider."""

    def __init__(self, config: EmbeddingProviderConfig) -> None:
        super().__init__(config)

        if not config.api_key or not config.api_key.get_secret_value().strip():
            raise EmbeddingProviderConfigurationError("Gemini API key is required.")

        model_info = GEMINI_MODELS.get(config.model)
        self._model = config.model
        self._dimensions = model_info.dimensions if model_info else 768

        self.lc_embeddings = GoogleGenerativeAIEmbeddings(
            model=self._model,
            google_api_key=config.api_key.get_secret_value().strip(),
        )

    @property
    def model_name(self) -> str:
        return self._model

    @property
    def dimensions(self) -> int:
        return self._dimensions

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        try:
            vectors = await retry_transient_async(
                lambda: self.lc_embeddings.aembed_documents(
                    texts,
                    output_dimensionality=self._dimensions,
                ),
                label="Gemini embeddings",
            )
            if len(vectors) != len(texts):
                raise EmbeddingGenerationError(
                    "Gemini returned an unexpected number of embeddings."
                )
            return vectors
        except Exception as exc:
            raise classify_embedding_error("Gemini", exc) from exc

    async def embed_one(self, text: str) -> list[float]:
        try:
            vector = await retry_transient_async(
                lambda: self.lc_embeddings.aembed_query(
                    text,
                    output_dimensionality=self._dimensions,
                ),
                label="Gemini embeddings",
            )
            if not vector:
                raise EmbeddingGenerationError("Gemini returned an empty embedding.")
            return vector
        except Exception as exc:
            raise classify_embedding_error("Gemini", exc) from exc
