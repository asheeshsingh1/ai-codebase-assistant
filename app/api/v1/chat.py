from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.container import AppContainer
from app.db.session import get_db
from app.schemas.chat import ChatRequest, ChatResponse, CitationResponse
from app.schemas.chat_history import ChatHistoryResponse, ChatMessageResponse
from app.services.chat.exceptions import ChatError, RepositoryNotIndexedError
from app.services.embeddings.exceptions import (
    EmbeddingAuthenticationError,
    EmbeddingMismatchError,
    EmbeddingProviderConfigurationError,
    EmbeddingProviderError,
    EmbeddingRateLimitError,
)
from app.services.llm.exceptions import (
    LLMAuthenticationError,
    LLMProviderConfigurationError,
    LLMProviderError,
    LLMRateLimitError,
)
from app.services.repository.exceptions import RepositoryNotFoundError

router = APIRouter(
    prefix="/repositories",
    tags=["Chat"],
)


@router.post(
    "/{repository_id}/chat",
    response_model=ChatResponse,
    status_code=status.HTTP_200_OK,
)
async def chat(
    repository_id: UUID,
    request: ChatRequest,
    db: AsyncSession = Depends(get_db),
) -> ChatResponse:
    """Ask a natural language question about a repository."""
    container = AppContainer(db)

    try:
        result = await container.chat_service.ask(
            repository_id=repository_id,
            question=request.question,
        )

        return ChatResponse(
            answer=result.answer,
            citations=[
                CitationResponse(
                    repository_file_id=citation.repository_file_id,
                    file_path=citation.file_path,
                    start_line=citation.start_line,
                    end_line=citation.end_line,
                )
                for citation in result.citations
            ],
        )

    except RepositoryNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except (RepositoryNotIndexedError, EmbeddingMismatchError) as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    except (
        ChatError,
        EmbeddingProviderConfigurationError,
        EmbeddingAuthenticationError,
        LLMProviderConfigurationError,
        LLMAuthenticationError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except (EmbeddingRateLimitError, LLMRateLimitError) as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc

    except (EmbeddingProviderError, LLMProviderError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to answer repository question: {exc}",
        ) from exc


@router.get(
    "/{repository_id}/messages",
    response_model=ChatHistoryResponse,
    status_code=status.HTTP_200_OK,
)
async def get_messages(
    repository_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> ChatHistoryResponse:
    """Return all chat messages for a repository."""
    container = AppContainer(db)

    repo = await container.repository_repo.get_by_id(repository_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository not found.",
        )

    messages = await container.chat_history_service.get_messages(
        repository_id=repository_id,
    )

    return ChatHistoryResponse(
        messages=[
            ChatMessageResponse(
                role=message.role,
                content=message.content,
                citations=message.citations,
            )
            for message in messages
        ]
    )
