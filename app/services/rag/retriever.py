from __future__ import annotations

from typing import Any
from uuid import UUID

from langchain_core.callbacks import (
    AsyncCallbackManagerForRetrieverRun,
    CallbackManagerForRetrieverRun,
)
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pydantic import ConfigDict


class PgVectorCodeRetriever(BaseRetriever):
    """LangChain BaseRetriever backed by pgvector + keyword code retrieval."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    retrieval_service: Any
    repository_id: UUID
    k: int = 10

    def _get_relevant_documents(
        self,
        query: str,
        *,
        run_manager: CallbackManagerForRetrieverRun,
    ) -> list[Document]:
        raise NotImplementedError(
            "Use async retrieval via ainvoke() or _aget_relevant_documents()."
        )

    async def _aget_relevant_documents(
        self,
        query: str,
        *,
        run_manager: AsyncCallbackManagerForRetrieverRun,
    ) -> list[Document]:
        results = await self.retrieval_service.retrieve(
            repository_id=self.repository_id,
            query=query,
            limit=self.k,
        )

        documents: list[Document] = []
        for result in results:
            chunk = result.chunk
            repo_file = chunk.repository_file
            documents.append(
                Document(
                    page_content=chunk.content,
                    metadata={
                        "chunk_id": str(chunk.id),
                        "repository_file_id": str(repo_file.id),
                        "file_path": repo_file.relative_path,
                        "language": repo_file.language or "text",
                        "chunk_type": chunk.chunk_type,
                        "symbol_name": chunk.symbol_name or "-",
                        "start_line": chunk.start_line,
                        "end_line": chunk.end_line,
                        "similarity": float(result.similarity),
                    },
                )
            )
        return documents
