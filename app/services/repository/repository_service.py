from __future__ import annotations

import shutil
from pathlib import Path
from urllib.parse import urlparse
from uuid import UUID

import structlog

from app.core.config import settings
from app.db.models.repository import Repository, RepositoryStatus
from app.repositories.repository import RepositoryRepository
from app.schemas.repository import RepositoryCreate, RepositoryResponse
from app.services.chunking.chunk_service import ChunkService
from app.services.embeddings.embedding_service import EmbeddingService
from app.services.file_indexer_service import FileIndexerService
from app.services.git_service import GitService
from app.services.repository.exceptions import (
    RepositoryAlreadyExistsError,
    RepositoryIndexingError,
    RepositoryNotFoundError,
)

logger = structlog.get_logger(__name__)


class RepositoryService:
    """Orchestrates repository cloning, indexing, chunking, and embedding."""

    def __init__(
        self,
        repository_repo: RepositoryRepository,
        git_service: GitService,
        file_indexer: FileIndexerService,
        chunk_service: ChunkService,
        embedding_service: EmbeddingService,
    ) -> None:
        self.repository_repo = repository_repo
        self.git_service = git_service
        self.file_indexer = file_indexer
        self.chunk_service = chunk_service
        self.embedding_service = embedding_service

    async def create_repository(
        self,
        payload: RepositoryCreate,
    ) -> Repository:
        normalized_url = self.git_service.validate_url(str(payload.git_url)).rstrip("/")
        existing = await self.repository_repo.get_by_git_url(normalized_url)
        if existing is None and normalized_url != str(payload.git_url):
            existing = await self.repository_repo.get_by_git_url(str(payload.git_url))

        if existing is not None:
            if existing.status == RepositoryStatus.FAILED:
                # Allow seamless retry of a previously failed indexing attempt
                if existing.local_path:
                    shutil.rmtree(existing.local_path, ignore_errors=True)
                await self.repository_repo.delete(existing)
            else:
                raise RepositoryAlreadyExistsError("Repository already exists")

        repo_name = self._extract_repo_name(normalized_url)

        repository = Repository(
            name=repo_name,
            git_url=normalized_url,
            default_branch=(
                payload.default_branch.strip() if payload.default_branch else "main"
            ),
            status=RepositoryStatus.CLONING,
        )

        repository = await self.repository_repo.create(repository)
        repo_id = repository.id
        storage_path = Path(settings.repository_storage_path) / str(repo_id)

        try:
            detected_branch = self.git_service.clone(
                repository.git_url,
                storage_path,
                branch=payload.default_branch,
            )

            repository.local_path = str(storage_path)
            repository.default_branch = detected_branch
            await self.repository_repo.update(repository)

            await self.file_indexer.index_repository(repository)
            chunks = await self.chunk_service.chunk_repository(repository)

            if not chunks:
                raise RepositoryIndexingError(
                    "No supported source code or documentation files were found "
                    "in this repository."
                )

            if settings.enable_embeddings:
                await self.embedding_service.embed_chunks(chunks)

            repository.status = RepositoryStatus.READY
            return await self.repository_repo.update(repository)

        except Exception as exc:
            logger.exception(
                "Repository indexing failed", repository_id=str(repo_id), error=str(exc)
            )

            try:
                await self.repository_repo.db.rollback()
            except Exception:
                pass

            shutil.rmtree(storage_path, ignore_errors=True)

            try:
                failed_repo = await self.repository_repo.get_by_id(repo_id)
                if failed_repo is not None:
                    failed_repo.status = RepositoryStatus.FAILED
                    failed_repo.local_path = None
                    await self.repository_repo.update(failed_repo)
            except Exception:
                pass

            raise

    @staticmethod
    def _extract_repo_name(url: str) -> str:
        path = urlparse(url).path
        name = path.rstrip("/").split("/")[-1].removesuffix(".git")
        return name or "repository"

    async def list_repositories(self) -> list[RepositoryResponse]:
        repositories = await self.repository_repo.list()
        return [
            RepositoryResponse.model_validate(repository) for repository in repositories
        ]

    async def delete_repository(self, repository_id: UUID) -> None:
        repo = await self.repository_repo.get_by_id(repository_id)

        if repo is None:
            raise RepositoryNotFoundError("Repository not found.")

        if repo.local_path:
            shutil.rmtree(repo.local_path, ignore_errors=True)

        await self.repository_repo.delete(repo)
