from __future__ import annotations

from uuid import UUID

from app.db.models.repository import RepositoryStatus
from app.repositories.repository import RepositoryRepository
from app.services.chat.chat_history_service import ChatHistoryService
from app.services.chat.exceptions import (
    ChatError,
    RepositoryNotIndexedError,
)
from app.services.chat.models import ChatResult
from app.services.llm.llm_service import LLMService
from app.services.rag.chain import CodebaseRAGChain
from app.services.repository.exceptions import RepositoryNotFoundError
from app.services.search.retrieval_service import RetrievalService


class ChatService:
    """Orchestrates repository Q&A via the LangChain LCEL RAG pipeline."""

    def __init__(
        self,
        retrieval_service: RetrievalService,
        llm_service: LLMService,
        chat_history_service: ChatHistoryService,
        repository_repo: RepositoryRepository | None = None,
    ) -> None:
        self.retrieval_service = retrieval_service
        self.llm_service = llm_service
        self.chat_history_service = chat_history_service
        self.repository_repo = repository_repo
        self.rag_chain = CodebaseRAGChain(
            retrieval_service=retrieval_service,
            llm_service=llm_service,
        )

    async def ask(
        self,
        repository_id: UUID,
        question: str,
    ) -> ChatResult:
        cleaned_question = question.strip()
        if not cleaned_question:
            raise ChatError("Question cannot be empty.")

        if self.repository_repo is not None:
            repo = await self.repository_repo.get_by_id(repository_id)
            if repo is None:
                raise RepositoryNotFoundError("Repository not found.")
            if repo.status != RepositoryStatus.READY:
                raise RepositoryNotIndexedError(
                    f"Repository '{repo.name}' is not ready for chat "
                    f"(status: {repo.status.value})."
                )

        prior_messages = await self.chat_history_service.get_messages(
            repository_id=repository_id,
        )

        # Run retrieval + LangChain generation before persisting so failed API calls
        # do not leave unanswered user prompts in chat history.
        result = await self.rag_chain.ainvoke(
            repository_id=repository_id,
            question=cleaned_question,
            history_messages=prior_messages,
            k=10,
        )

        await self.chat_history_service.save_user_message(
            repository_id=repository_id,
            content=cleaned_question,
        )

        await self.chat_history_service.save_assistant_message(
            repository_id=repository_id,
            content=result.answer,
            citations=[
                {
                    "repository_file_id": str(citation.repository_file_id),
                    "file_path": citation.file_path,
                    "start_line": citation.start_line,
                    "end_line": citation.end_line,
                }
                for citation in result.citations
            ],
        )

        return result
