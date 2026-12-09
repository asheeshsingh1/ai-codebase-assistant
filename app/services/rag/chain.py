from __future__ import annotations

from uuid import UUID

from langchain_core.documents import Document
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.runnables import RunnableLambda, RunnableParallel

from app.services.chat.models import ChatResult, Citation
from app.services.llm.exceptions import ChatCompletionError
from app.services.llm.langchain_provider import classify_llm_error
from app.services.llm.llm_service import LLMService
from app.services.llm.models import ChatMessage, ChatRole
from app.services.rag.retriever import PgVectorCodeRetriever
from app.services.retry import retry_transient_async
from app.services.search.retrieval_service import RetrievalService


class CodebaseRAGChain:
    """LangChain LCEL RAG chain with conversation history and grounded citations."""

    SYSTEM_PROMPT = """
You are an expert software engineer helping developers understand a codebase across any
programming language.

Answer ONLY using the repository context provided.

Rules:
- Never invent files, APIs, classes, structs, functions, or symbols.
- If the provided context does not contain the answer, clearly explain what is missing
  instead of guessing.
- Mention exact filenames and symbol names when referring to code.
- Explain how multiple files or modules interact when relevant.
- Keep answers concise, accurate, and well-structured.
""".strip()

    HUMAN_TEMPLATE = """
Repository Context

{context}

----------------------------------------

Question

{question}
""".strip()

    def __init__(
        self,
        retrieval_service: RetrievalService,
        llm_service: LLMService,
    ) -> None:
        self.retrieval_service = retrieval_service
        self.llm_service = llm_service
        self.prompt = ChatPromptTemplate.from_messages(
            [
                ("system", self.SYSTEM_PROMPT),
                MessagesPlaceholder(variable_name="chat_history"),
                ("human", self.HUMAN_TEMPLATE),
            ]
        )

    @staticmethod
    def format_documents(docs: list[Document]) -> str:
        sections: list[str] = []
        for idx, doc in enumerate(docs, start=1):
            meta = doc.metadata
            lang = meta.get("language", "text")
            section = "\n".join(
                [
                    f"Context #{idx}",
                    f"Similarity : {meta.get('similarity', 0.0):.3f}",
                    f"File       : {meta.get('file_path', 'unknown')}",
                    f"Language   : {lang}",
                    f"Type       : {meta.get('chunk_type', 'text')}",
                    f"Symbol     : {meta.get('symbol_name', '-')}",
                    f"Lines      : "
                    f"{meta.get('start_line', 1)}-{meta.get('end_line', 1)}",
                    "",
                    "Code:",
                    f"```{lang}",
                    doc.page_content,
                    "```",
                ]
            )
            sections.append(section)
        return "\n\n".join(sections)

    @staticmethod
    def to_langchain_history(history_messages: list) -> list[BaseMessage]:
        lc_history: list[BaseMessage] = []
        for msg in history_messages[-6:]:
            role = getattr(msg, "role", "")
            content = getattr(msg, "content", "")
            if not content:
                continue
            if role == "user":
                lc_history.append(HumanMessage(content=content))
            elif role == "assistant":
                lc_history.append(AIMessage(content=content))
        return lc_history

    @staticmethod
    def extract_citations(docs: list[Document]) -> list[Citation]:
        citations: list[Citation] = []
        seen: set[tuple[str, int, int]] = set()
        for doc in docs:
            meta = doc.metadata
            file_id = str(meta.get("repository_file_id", ""))
            file_path = str(meta.get("file_path", ""))
            start_line = int(meta.get("start_line", 1))
            end_line = int(meta.get("end_line", start_line))
            key = (file_id, start_line, end_line)
            if not file_id or key in seen:
                continue
            seen.add(key)
            citations.append(
                Citation(
                    repository_file_id=UUID(file_id),
                    file_path=file_path,
                    start_line=start_line,
                    end_line=end_line,
                )
            )
        return citations

    async def ainvoke(
        self,
        *,
        repository_id: UUID,
        question: str,
        history_messages: list | None = None,
        k: int = 10,
    ) -> ChatResult:
        retriever = PgVectorCodeRetriever(
            retrieval_service=self.retrieval_service,
            repository_id=repository_id,
            k=k,
        )

        docs = await retriever.ainvoke(question)

        if not docs:
            return ChatResult(
                answer=(
                    "I could not find relevant indexed code chunks in this repository "
                    "matching your question. Try referencing a specific filename, "
                    "symbol, or concept present in the codebase."
                ),
                citations=[],
            )

        lc_history = self.to_langchain_history(history_messages or [])
        context_text = self.format_documents(docs)
        citations = self.extract_citations(docs)

        chat_model = self.llm_service.chat_model
        if chat_model is not None:
            chain = (
                RunnableParallel(
                    {
                        "context": RunnableLambda(lambda _: context_text),
                        "question": RunnableLambda(lambda x: x["question"]),
                        "chat_history": RunnableLambda(lambda x: x["chat_history"]),
                    }
                )
                | self.prompt
                | chat_model
                | StrOutputParser()
            )
            try:
                provider_name = self.llm_service.provider.provider_name.value.title()
                answer = await retry_transient_async(
                    lambda: chain.ainvoke(
                        {
                            "question": question,
                            "chat_history": lc_history,
                        }
                    ),
                    label=provider_name,
                )
            except Exception as exc:
                provider_name = self.llm_service.provider.provider_name.value.title()
                raise classify_llm_error(provider_name, exc) from exc
        else:
            # Fallback if a custom mock LLMProvider is injected in tests
            messages = [
                ChatMessage(role=ChatRole.SYSTEM, content=self.SYSTEM_PROMPT),
                ChatMessage(
                    role=ChatRole.USER,
                    content=self.HUMAN_TEMPLATE.format(
                        context=context_text,
                        question=question,
                    ),
                ),
            ]
            answer = await self.llm_service.generate(messages)

        if not answer or not answer.strip():
            raise ChatCompletionError("The language model returned an empty response.")

        return ChatResult(
            answer=answer,
            citations=citations,
        )
