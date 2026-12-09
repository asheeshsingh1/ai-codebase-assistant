from __future__ import annotations

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI

from app.services.llm.base import LLMProvider
from app.services.llm.config import LLMProviderConfig
from app.services.llm.exceptions import (
    ChatCompletionError,
    LLMAuthenticationError,
    LLMProviderConfigurationError,
    LLMProviderError,
    LLMRateLimitError,
)
from app.services.llm.models import ChatMessage, ChatRole, LLMProviderType
from app.services.retry import retry_transient_async


def classify_llm_error(provider: str, exc: Exception) -> LLMProviderError:
    """Classify SDK/HTTP errors from LangChain chat models into typed exceptions."""
    if isinstance(exc, LLMProviderError):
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
        return LLMAuthenticationError(
            f"{provider} authentication failed. Verify your API key: {msg}"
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
        return LLMRateLimitError(f"{provider} rate limit or quota exceeded: {msg}")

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
        return LLMProviderConfigurationError(f"{provider} model error: {msg}")

    return ChatCompletionError(f"{provider} chat completion failed: {msg}")


class LangChainLLMProvider(LLMProvider):
    """Unified LangChain BaseChatModel-backed LLM provider."""

    OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

    def __init__(self, config: LLMProviderConfig) -> None:
        super().__init__(config)
        self.chat_model: BaseChatModel = self._create_chat_model(config)

    def _create_chat_model(self, config: LLMProviderConfig) -> BaseChatModel:
        api_key = config.api_key.get_secret_value().strip() if config.api_key else ""
        if not api_key:
            raise LLMProviderConfigurationError(
                f"{config.provider.value.title()} API key is required."
            )

        if not config.model or not config.model.strip():
            raise LLMProviderConfigurationError("LLM model name is required.")

        match config.provider:
            case LLMProviderType.OPENAI:
                return ChatOpenAI(
                    model=config.model,
                    api_key=api_key,
                    temperature=config.temperature,
                    max_tokens=config.max_tokens,
                    timeout=120,
                )

            case LLMProviderType.OPENROUTER:
                return ChatOpenAI(
                    model=config.model,
                    api_key=api_key,
                    base_url=self.OPENROUTER_BASE_URL,
                    temperature=config.temperature,
                    max_tokens=config.max_tokens,
                    timeout=120,
                )

            case LLMProviderType.GEMINI:
                return ChatGoogleGenerativeAI(
                    model=config.model,
                    google_api_key=api_key,
                    temperature=config.temperature,
                    max_output_tokens=config.max_tokens,
                    timeout=120,
                )

            case LLMProviderType.ANTHROPIC:
                raise LLMProviderConfigurationError(
                    "Anthropic provider is not configured in this build."
                )

            case _:
                raise LLMProviderConfigurationError(
                    f"Unsupported LLM provider: {config.provider}"
                )

    @staticmethod
    def _extract_response_text(response: BaseMessage) -> str:
        text_attr = getattr(response, "text", None)
        if isinstance(text_attr, str) and text_attr.strip():
            return text_attr
        content = response.content
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if isinstance(item, str):
                    parts.append(item)
                elif isinstance(item, dict) and isinstance(item.get("text"), str):
                    parts.append(item["text"])
            if parts:
                return "".join(parts)
        return str(content)

    async def generate(self, messages: list[ChatMessage]) -> str:
        lc_messages: list[BaseMessage] = []
        for msg in messages:
            if msg.role == ChatRole.SYSTEM:
                lc_messages.append(SystemMessage(content=msg.content))
            elif msg.role == ChatRole.ASSISTANT:
                lc_messages.append(AIMessage(content=msg.content))
            else:
                lc_messages.append(HumanMessage(content=msg.content))

        try:
            response = await retry_transient_async(
                lambda: self.chat_model.ainvoke(lc_messages),
                label=self.provider_name.value.title(),
            )
            content = self._extract_response_text(response)
            if not content or not content.strip():
                raise ChatCompletionError(
                    f"{self.provider_name.value} returned an empty response."
                )
            return content
        except Exception as exc:
            raise classify_llm_error(self.provider_name.value.title(), exc) from exc
