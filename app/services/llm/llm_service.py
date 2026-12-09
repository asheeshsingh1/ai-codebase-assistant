from __future__ import annotations

from langchain_core.language_models.chat_models import BaseChatModel

from app.services.llm.base import LLMProvider
from app.services.llm.models import ChatMessage


class LLMService:
    """Thin service wrapper around a LangChain-backed LLMProvider."""

    def __init__(self, provider: LLMProvider) -> None:
        self.provider = provider

    @property
    def chat_model(self) -> BaseChatModel | None:
        return getattr(self.provider, "chat_model", None)

    async def generate(self, messages: list[ChatMessage]) -> str:
        return await self.provider.generate(messages)
