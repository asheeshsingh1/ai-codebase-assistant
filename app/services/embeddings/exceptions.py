# app/services/embeddings/exceptions.py
class EmbeddingProviderError(Exception):
    """Base exception for embedding providers."""


class EmbeddingProviderConfigurationError(EmbeddingProviderError):
    """Raised when provider configuration or model is invalid."""


class EmbeddingAuthenticationError(EmbeddingProviderError):
    """Raised when the embedding provider rejects the API key/credentials."""


class EmbeddingRateLimitError(EmbeddingProviderError):
    """Raised when the embedding provider rate-limits or exhausts quota."""


class EmbeddingGenerationError(EmbeddingProviderError):
    """Raised when embedding generation fails."""


class EmbeddingMismatchError(EmbeddingProviderError):
    """Raised when stored embeddings use a different provider/model."""
