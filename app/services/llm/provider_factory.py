from __future__ import annotations

from app.services.llm.base import LLMProvider
from app.services.llm.config import LLMProviderConfig
from app.services.llm.langchain_provider import LangChainLLMProvider


class LLMProviderFactory:
    """Factory responsible for creating LangChain-backed LLM provider instances."""

    @staticmethod
    def create(config: LLMProviderConfig) -> LLMProvider:
        return LangChainLLMProvider(config)
