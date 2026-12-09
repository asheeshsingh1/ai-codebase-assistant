from __future__ import annotations

from uuid import UUID

from app.core.config import settings
from app.repositories.search import SearchRepository
from app.services.embeddings.embedding_service import EmbeddingService
from app.services.embeddings.exceptions import EmbeddingMismatchError
from app.services.search.models import SearchResult


class RetrievalService:
    """Retrieves the most relevant code chunks using pgvector + lexical fallback."""

    def __init__(
        self,
        embedding_service: EmbeddingService,
        search_repository: SearchRepository,
    ) -> None:
        self.embedding_service = embedding_service
        self.search_repository = search_repository

    async def retrieve(
        self,
        repository_id: UUID,
        query: str,
        limit: int = 10,
    ) -> list[SearchResult]:
        if not query or not query.strip():
            return []

        provider_name = self.embedding_service.provider.provider.value
        model_name = self.embedding_service.provider.model

        if settings.enable_embeddings:
            profiles = await self.search_repository.get_embedding_profiles(
                repository_id
            )
            if profiles:
                matching = [
                    p for p in profiles if p[0] == provider_name and p[1] == model_name
                ]
                if not matching:
                    old_provider, old_model, old_dim = profiles[0]
                    raise EmbeddingMismatchError(
                        f"Repository embeddings were created with "
                        f"{old_provider}/{old_model} ({old_dim}d), while current "
                        f"configuration uses {provider_name}/{model_name}. "
                        "Re-index the repository or switch the embedding config."
                    )

                query_embedding = await self.embedding_service.embed_query(query)

                results = await self.search_repository.similarity_search(
                    repository_id=repository_id,
                    embedding=query_embedding,
                    provider=provider_name,
                    model=model_name,
                    limit=limit,
                    min_similarity=0.28,
                )

                if not results:
                    results = await self.search_repository.similarity_search(
                        repository_id=repository_id,
                        embedding=query_embedding,
                        provider=provider_name,
                        model=model_name,
                        limit=limit,
                        min_similarity=0.0,
                    )

                if len(results) < 3:
                    lexical = await self.search_repository.keyword_search(
                        repository_id=repository_id,
                        query=query,
                        limit=max(1, limit - len(results)),
                    )
                    seen_ids = {r.chunk.id for r in results}
                    for item in lexical:
                        if item.chunk.id not in seen_ids:
                            results.append(item)
                            seen_ids.add(item.chunk.id)

                return results[:limit]

        # Fallback when embeddings are disabled or absent
        return await self.search_repository.keyword_search(
            repository_id=repository_id,
            query=query,
            limit=limit,
        )
