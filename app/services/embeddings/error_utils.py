from __future__ import annotations

from app.services.embeddings.exceptions import (
    EmbeddingAuthenticationError,
    EmbeddingGenerationError,
    EmbeddingProviderConfigurationError,
    EmbeddingProviderError,
    EmbeddingRateLimitError,
)


def classify_embedding_error(provider: str, exc: Exception) -> EmbeddingProviderError:
    """Map provider/LangChain SDK errors into structured embedding exceptions."""
    if isinstance(exc, EmbeddingProviderError):
        return exc

    msg = str(exc)
    lower = msg.lower()

    if any(
        token in lower
        for token in (
            "401",
            "403",
            "unauthenticated",
            "api key not valid",
            "invalid api key",
            "incorrect api key",
            "access_token_type_unsupported",
            "unauthorized",
            "permission_denied",
        )
    ):
        return EmbeddingAuthenticationError(
            f"{provider} embedding authentication failed. Verify your API key: {msg}"
        )

    if any(
        token in lower
        for token in (
            "429",
            "rate limit",
            "quota",
            "resource_exhausted",
            "too many requests",
        )
    ):
        return EmbeddingRateLimitError(
            f"{provider} embedding rate limit or quota exceeded: {msg}"
        )

    if any(
        token in lower
        for token in (
            "404",
            "not_found",
            "model not found",
            "is not found for api version",
            "unsupported",
        )
    ):
        return EmbeddingProviderConfigurationError(
            f"{provider} embedding model error: {msg}"
        )

    return EmbeddingGenerationError(f"{provider} embedding failed: {msg}")
