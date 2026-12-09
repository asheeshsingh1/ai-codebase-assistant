from __future__ import annotations

import ssl
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.db.models.repository import RepositoryStatus
from app.schemas.chat import CitationResponse
from app.services.chat.chat_service import ChatService
from app.services.chat.exceptions import ChatError, RepositoryNotIndexedError
from app.services.chunking.chunk_factory import ChunkFactory
from app.services.chunking.langchain_chunker import LangChainCodeChunker
from app.services.embeddings.error_utils import classify_embedding_error
from app.services.embeddings.exceptions import (
    EmbeddingAuthenticationError,
    EmbeddingMismatchError,
    EmbeddingRateLimitError,
)
from app.services.file_scanner import FileScanner
from app.services.git_service import GitService
from app.services.llm.exceptions import LLMAuthenticationError, LLMRateLimitError
from app.services.llm.langchain_provider import classify_llm_error
from app.services.rag.chain import CodebaseRAGChain
from app.services.retry import retry_transient_async
from app.services.repository.exceptions import (
    InvalidRepositoryUrlError,
    RepositoryAlreadyExistsError,
    RepositoryIndexingError,
    RepositoryNotFoundError,
)
from app.services.repository.repository_service import RepositoryService
from app.services.repository_file.exceptions import RepositoryFileNotFoundError
from app.services.repository_file.repository_file_service import RepositoryFileService
from app.services.search.models import SearchResult
from app.services.search.retrieval_service import RetrievalService


def test_file_scanner_supports_all_languages_and_filters_unsafe_files(tmp_path: Path):
    samples = {
        "main.py": "def hello():\n    return 'py'\n",
        "src/app.ts": "export function greet(): string { return 'ts'; }\n",
        "cmd/server.go": "package main\nfunc main() {}\n",
        "src/lib.rs": "pub fn add(a: i32, b: i32) -> i32 { a + b }\n",
        "App.java": "public class App { public static void main(String[] args) {} }\n",
        "script.rb": "def hi; puts 'hi'; end\n",
        "schema.sql": "CREATE TABLE users (id INT PRIMARY KEY);\n",
        "infra/main.tf": 'resource "aws_s3_bucket" "b" {}\n',
        "Dockerfile": "FROM python:3.12-slim\n",
        "Makefile": "test:\n\tpytest\n",
        "node_modules/pkg/index.js": "ignored\n",
        ".git/config": "ignored\n",
    }
    for rel, content in samples.items():
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    # Binary file (contains null byte)
    (tmp_path / "binary.py").write_bytes(b"\x00\x01\x02def fake(): pass")
    # Oversized file (> 1MB)
    (tmp_path / "huge.js").write_text("x" * 1_100_000, encoding="utf-8")
    # Empty file
    (tmp_path / "empty.go").write_text("", encoding="utf-8")

    scanner = FileScanner()
    scanned = scanner.scan(tmp_path)
    by_path = {item["relative_path"]: item for item in scanned}

    assert "main.py" in by_path and by_path["main.py"]["language"] == "python"
    assert "src/app.ts" in by_path and by_path["src/app.ts"]["language"] == "typescript"
    assert "cmd/server.go" in by_path and by_path["cmd/server.go"]["language"] == "go"
    assert "src/lib.rs" in by_path and by_path["src/lib.rs"]["language"] == "rust"
    assert "App.java" in by_path and by_path["App.java"]["language"] == "java"
    assert "script.rb" in by_path and by_path["script.rb"]["language"] == "ruby"
    assert "schema.sql" in by_path and by_path["schema.sql"]["language"] == "sql"
    assert "infra/main.tf" in by_path and by_path["infra/main.tf"]["language"] == "hcl"
    assert "Dockerfile" in by_path and by_path["Dockerfile"]["language"] == "dockerfile"
    assert "Makefile" in by_path and by_path["Makefile"]["language"] == "makefile"

    assert "node_modules/pkg/index.js" not in by_path
    assert ".git/config" not in by_path
    assert "binary.py" not in by_path
    assert "huge.js" not in by_path
    assert "empty.go" not in by_path


def test_langchain_chunker_handles_multiple_languages():
    factory = ChunkFactory()

    go_code = (
        "package main\n\nfunc HandleRequest(id string) error {\n    return nil\n}\n"
    )
    go_chunks = factory.get_chunker(".go", "go").chunk(go_code)
    assert len(go_chunks) >= 1
    assert go_chunks[0].start_line == 1
    assert go_chunks[0].symbol_name == "HandleRequest"

    rust_code = "pub struct Engine {\n    pub active: bool,\n}\n\npub fn start() {}\n"
    rust_chunks = factory.get_chunker(".rs", "rust").chunk(rust_code)
    assert len(rust_chunks) >= 1
    assert rust_chunks[0].symbol_name == "Engine"

    sql_code = "CREATE TABLE deployments (\n    id UUID PRIMARY KEY\n);\n"
    sql_chunks = factory.get_chunker(".sql", "sql").chunk(sql_code)
    assert len(sql_chunks) >= 1
    assert sql_chunks[0].symbol_name == "deployments"

    assert isinstance(factory.get_chunker(".ts", "typescript"), LangChainCodeChunker)
    assert factory.get_chunker(".rs", "rust").chunk("   \n  ") == []


def test_git_service_url_validation():
    git = GitService()
    assert (
        git.validate_url("https://github.com/owner/repo")
        == "https://github.com/owner/repo"
    )
    with pytest.raises(InvalidRepositoryUrlError):
        git.validate_url("file:///etc/passwd")
    with pytest.raises(InvalidRepositoryUrlError):
        git.validate_url("https://github.com/onlyowner")


def test_error_classifiers():
    assert isinstance(
        classify_embedding_error(
            "Gemini", RuntimeError("401 UNAUTHENTICATED: API key not valid")
        ),
        EmbeddingAuthenticationError,
    )
    assert isinstance(
        classify_embedding_error("OpenRouter", RuntimeError("429 Too Many Requests")),
        EmbeddingRateLimitError,
    )
    assert isinstance(
        classify_llm_error("Gemini", RuntimeError("403 PERMISSION_DENIED")),
        LLMAuthenticationError,
    )
    assert isinstance(
        classify_llm_error("OpenAI", RuntimeError("429 rate limit exceeded")),
        LLMRateLimitError,
    )


@pytest.mark.asyncio
async def test_retrieval_service_detects_embedding_mismatch():
    repo_id = uuid4()
    emb_service = MagicMock()
    emb_service.provider = SimpleNamespace(
        provider=SimpleNamespace(value="gemini"),
        model="gemini-embedding-001",
    )
    search_repo = MagicMock()
    search_repo.get_embedding_profiles = AsyncMock(
        return_value=[("openrouter", "nvidia/nemotron-3-embed-1b:free", 2048)]
    )

    service = RetrievalService(emb_service, search_repo)
    with pytest.raises(EmbeddingMismatchError):
        await service.retrieve(repo_id, "how does auth work?")


@pytest.mark.asyncio
async def test_langchain_rag_chain_returns_empty_message_and_dedupes_citations():
    repo_id = uuid4()
    file_id = uuid4()

    retrieval_service = MagicMock()
    retrieval_service.retrieve = AsyncMock(return_value=[])
    llm_service = MagicMock()
    llm_service.chat_model = None
    llm_service.generate = AsyncMock()

    chain = CodebaseRAGChain(retrieval_service, llm_service)
    empty_result = await chain.ainvoke(repository_id=repo_id, question="anything")
    assert "could not find relevant" in empty_result.answer.lower()
    assert empty_result.citations == []
    llm_service.generate.assert_not_awaited()

    chunk = SimpleNamespace(
        id=uuid4(),
        content="func main() {}",
        chunk_type="function",
        symbol_name="main",
        start_line=1,
        end_line=3,
        repository_file=SimpleNamespace(
            id=file_id,
            relative_path="cmd/main.go",
            language="go",
        ),
    )
    retrieval_service.retrieve = AsyncMock(
        return_value=[
            SearchResult(chunk=chunk, similarity=0.9),
            SearchResult(chunk=chunk, similarity=0.85),
        ]
    )
    llm_service.generate = AsyncMock(return_value="Look at cmd/main.go.")

    res = await chain.ainvoke(repository_id=repo_id, question="where is main?")
    assert res.answer == "Look at cmd/main.go."
    assert len(res.citations) == 1
    assert res.citations[0].file_path == "cmd/main.go"
    assert res.citations[0].repository_file_id == file_id

    serialized = CitationResponse(
        repository_file_id=res.citations[0].repository_file_id,
        file_path=res.citations[0].file_path,
        start_line=res.citations[0].start_line,
        end_line=res.citations[0].end_line,
    )
    assert serialized.repository_file_id == file_id


@pytest.mark.asyncio
async def test_chat_service_validates_repo_status_and_blank_question():
    repo_id = uuid4()
    repo_repo = MagicMock()
    repo_repo.get_by_id = AsyncMock(return_value=None)

    service = ChatService(
        retrieval_service=MagicMock(),
        llm_service=MagicMock(),
        chat_history_service=MagicMock(),
        repository_repo=repo_repo,
    )

    with pytest.raises(ChatError):
        await service.ask(repo_id, "   ")

    with pytest.raises(RepositoryNotFoundError):
        await service.ask(repo_id, "what is this?")

    repo_repo.get_by_id = AsyncMock(
        return_value=SimpleNamespace(
            id=repo_id, name="demo", status=RepositoryStatus.FAILED
        )
    )
    with pytest.raises(RepositoryNotIndexedError):
        await service.ask(repo_id, "what is this?")


@pytest.mark.asyncio
async def test_repository_service_rejects_ready_repo_and_handles_empty_chunks(
    tmp_path: Path,
):
    existing_ready = SimpleNamespace(
        id=uuid4(),
        status=RepositoryStatus.READY,
        local_path=None,
    )
    repo_repo = MagicMock()
    repo_repo.get_by_git_url = AsyncMock(return_value=existing_ready)

    service = RepositoryService(
        repository_repo=repo_repo,
        git_service=GitService(),
        file_indexer=MagicMock(),
        chunk_service=MagicMock(),
        embedding_service=MagicMock(),
    )

    payload = SimpleNamespace(
        git_url="https://github.com/owner/repo", default_branch=None
    )
    with pytest.raises(RepositoryAlreadyExistsError):
        await service.create_repository(payload)

    # Empty chunks should fail cleanly with RepositoryIndexingError and mark FAILED
    created = SimpleNamespace(
        id=uuid4(),
        name="repo",
        git_url="https://github.com/owner/repo",
        default_branch="main",
        local_path=None,
        status=RepositoryStatus.CLONING,
    )
    repo_repo.get_by_git_url = AsyncMock(return_value=None)
    repo_repo.create = AsyncMock(return_value=created)
    repo_repo.update = AsyncMock(return_value=created)
    repo_repo.get_by_id = AsyncMock(return_value=created)
    repo_repo.db = MagicMock()
    repo_repo.db.rollback = AsyncMock()

    git_service = MagicMock()
    git_service.validate_url = lambda u: u
    git_service.clone = MagicMock(return_value="main")
    file_indexer = MagicMock()
    file_indexer.index_repository = AsyncMock()
    chunk_service = MagicMock()
    chunk_service.chunk_repository = AsyncMock(return_value=[])

    service2 = RepositoryService(
        repository_repo=repo_repo,
        git_service=git_service,
        file_indexer=file_indexer,
        chunk_service=chunk_service,
        embedding_service=MagicMock(),
    )
    with pytest.raises(RepositoryIndexingError):
        await service2.create_repository(payload)
    assert created.status == RepositoryStatus.FAILED


@pytest.mark.asyncio
async def test_repository_file_service_blocks_path_traversal(tmp_path: Path):
    repo_id = uuid4()
    file_id = uuid4()
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (tmp_path / "secret.txt").write_text("top secret", encoding="utf-8")

    repo_repo = MagicMock()
    repo_repo.get_by_id = AsyncMock(
        return_value=SimpleNamespace(id=repo_id, local_path=str(repo_dir))
    )
    file_repo = MagicMock()
    file_repo.get_by_id = AsyncMock(
        return_value=SimpleNamespace(
            id=file_id,
            repository_id=repo_id,
            relative_path="../secret.txt",
            language="text",
            extension=".txt",
        )
    )

    svc = RepositoryFileService(repo_repo, file_repo)
    with pytest.raises(RepositoryFileNotFoundError):
        await svc.get_file_content(file_id)


@pytest.mark.asyncio
async def test_retry_transient_async_recovers_from_ssl_error_and_stops_on_auth():
    attempts = 0

    async def flaky_ssl_call() -> str:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise ssl.SSLError(
                "[SSL: SSLV3_ALERT_BAD_RECORD_MAC] ssl/tls alert bad record mac"
            )
        return "ok"

    result = await retry_transient_async(
        flaky_ssl_call,
        attempts=3,
        base_delay=0.01,
        label="Gemini",
    )
    assert result == "ok"
    assert attempts == 2

    auth_attempts = 0

    async def auth_fail() -> str:
        nonlocal auth_attempts
        auth_attempts += 1
        raise RuntimeError("401 Unauthorized: API key not valid")

    with pytest.raises(RuntimeError):
        await retry_transient_async(
            auth_fail,
            attempts=3,
            base_delay=0.01,
            label="Gemini",
        )
    assert auth_attempts == 1
