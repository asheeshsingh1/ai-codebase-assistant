from __future__ import annotations

import re
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.db.models.chunk_embedding import ChunkEmbedding
from app.db.models.file_chunk import FileChunk
from app.db.models.repository_file import RepositoryFile
from app.services.search.models import SearchResult


class SearchRepository:
    """Repository responsible for pgvector similarity and keyword fallback search."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_embedding_profiles(
        self,
        repository_id: UUID,
    ) -> list[tuple[str, str, int]]:
        """Return distinct (provider, model, dimensions) indexed for a repository."""
        stmt = (
            select(
                ChunkEmbedding.provider,
                ChunkEmbedding.model,
                ChunkEmbedding.dimensions,
            )
            .join(FileChunk, ChunkEmbedding.chunk_id == FileChunk.id)
            .join(RepositoryFile, RepositoryFile.id == FileChunk.repository_file_id)
            .where(RepositoryFile.repository_id == repository_id)
            .distinct()
        )
        result = await self.db.execute(stmt)
        return [(row[0], row[1], row[2]) for row in result.all()]

    async def count_chunks(self, repository_id: UUID) -> int:
        stmt = (
            select(func.count(FileChunk.id))
            .join(RepositoryFile, RepositoryFile.id == FileChunk.repository_file_id)
            .where(RepositoryFile.repository_id == repository_id)
        )
        result = await self.db.execute(stmt)
        return int(result.scalar_one() or 0)

    async def similarity_search(
        self,
        repository_id: UUID,
        embedding: list[float],
        *,
        provider: str | None = None,
        model: str | None = None,
        limit: int = 10,
        min_similarity: float | None = 0.28,
    ) -> list[SearchResult]:
        similarity = (1 - ChunkEmbedding.embedding.cosine_distance(embedding)).label(
            "similarity"
        )

        stmt = (
            select(FileChunk, similarity)
            .join(ChunkEmbedding, ChunkEmbedding.chunk_id == FileChunk.id)
            .join(RepositoryFile, RepositoryFile.id == FileChunk.repository_file_id)
            .where(RepositoryFile.repository_id == repository_id)
            .options(joinedload(FileChunk.repository_file))
        )

        if provider is not None:
            stmt = stmt.where(ChunkEmbedding.provider == provider)

        if model is not None:
            stmt = stmt.where(ChunkEmbedding.model == model)

        if min_similarity is not None:
            stmt = stmt.where(similarity >= min_similarity)

        stmt = stmt.order_by(similarity.desc()).limit(limit)

        result = await self.db.execute(stmt)
        rows = result.all()

        return [
            SearchResult(
                chunk=chunk,
                similarity=float(similarity_score),
            )
            for chunk, similarity_score in rows
        ]

    async def keyword_search(
        self,
        repository_id: UUID,
        query: str,
        *,
        limit: int = 6,
    ) -> list[SearchResult]:
        """Fallback lexical search over symbol names, file paths, and chunk content."""
        terms = [
            term
            for term in re.findall(r"[A-Za-z0-9_./-]{3,}", query)
            if term.lower()
            not in {
                "the",
                "and",
                "for",
                "with",
                "what",
                "how",
                "does",
                "this",
                "that",
                "where",
            }
        ][:5]

        if not terms:
            return []

        conditions = []
        for term in terms:
            pattern = f"%{term}%"
            conditions.append(FileChunk.symbol_name.ilike(pattern))
            conditions.append(FileChunk.content.ilike(pattern))
            conditions.append(RepositoryFile.relative_path.ilike(pattern))

        stmt = (
            select(FileChunk)
            .join(RepositoryFile, RepositoryFile.id == FileChunk.repository_file_id)
            .where(RepositoryFile.repository_id == repository_id)
            .where(or_(*conditions))
            .options(joinedload(FileChunk.repository_file))
            .limit(limit)
        )

        result = await self.db.execute(stmt)
        chunks = result.scalars().all()

        return [SearchResult(chunk=chunk, similarity=0.25) for chunk in chunks]
