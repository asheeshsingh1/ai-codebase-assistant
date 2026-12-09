from __future__ import annotations

from app.services.chunking.base_chunker import BaseChunker
from app.services.chunking.langchain_chunker import LangChainCodeChunker
from app.services.chunking.python_chunker import PythonChunker


class ChunkFactory:
    """Factory responsible for selecting a language-appropriate chunker."""

    def __init__(self) -> None:
        self._python_chunker = PythonChunker()
        self._chunker_cache: dict[tuple[str | None, str | None], BaseChunker] = {}

    def get_chunker(
        self,
        extension: str | None,
        language: str | None = None,
    ) -> BaseChunker:
        ext = extension.lower() if extension else None
        lang = language.lower() if language else None

        if ext in {".py", ".pyi"} or lang == "python":
            return self._python_chunker

        key = (ext, lang)
        if key not in self._chunker_cache:
            self._chunker_cache[key] = LangChainCodeChunker(
                extension=ext,
                language_name=lang,
            )
        return self._chunker_cache[key]
