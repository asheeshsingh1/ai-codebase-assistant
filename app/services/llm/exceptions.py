# app/services/llm/exceptions.py
from __future__ import annotations


class LLMProviderError(Exception):
    """Base exception for all LLM provider errors."""


class LLMProviderConfigurationError(LLMProviderError):
    """Raised when an LLM provider or model is misconfigured."""


class LLMAuthenticationError(LLMProviderError):
    """Raised when the LLM provider rejects API credentials."""


class LLMRateLimitError(LLMProviderError):
    """Raised when the LLM provider rate-limits or exhausts quota."""


class ChatCompletionError(LLMProviderError):
    """Raised when chat completion generation fails."""
