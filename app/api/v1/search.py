from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.container import AppContainer
from app.db.models.repository import RepositoryStatus
from app.db.session import get_db
from app.services.embeddings.exceptions import (
    EmbeddingAuthenticationError,
    EmbeddingMismatchError,
    EmbeddingProviderConfigurationError,
    EmbeddingProviderError,
    EmbeddingRateLimitError,
)

router = APIRouter(prefix="/search", tags=["search"])


@router.get("/{repository_id}")
async def search(
    repository_id: UUID,
    query: str = Query(..., min_length=1),
    limit: int = Query(5, ge=1, le=25),
    db: AsyncSession = Depends(get_db),
):
    container = AppContainer(db)

    repo = await container.repository_repo.get_by_id(repository_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository not found.",
        )

    if repo.status != RepositoryStatus.READY:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Repository '{repo.name}' is not ready for search "
                f"(status: {repo.status.value})."
            ),
        )

    try:
        results = await container.retrieval_service.retrieve(
            repository_id=repository_id,
            query=query,
            limit=limit,
        )
        return [
            {
                "file_path": r.chunk.repository_file.relative_path,
                "language": r.chunk.repository_file.language,
                "chunk_type": r.chunk.chunk_type,
                "symbol_name": r.chunk.symbol_name,
                "start_line": r.chunk.start_line,
                "end_line": r.chunk.end_line,
                "similarity": r.similarity,
                "content": r.chunk.content,
            }
            for r in results
        ]
    except EmbeddingMismatchError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except (EmbeddingProviderConfigurationError, EmbeddingAuthenticationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except EmbeddingRateLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc
    except EmbeddingProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
