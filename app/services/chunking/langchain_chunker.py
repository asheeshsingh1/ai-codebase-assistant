from __future__ import annotations

import re

from langchain_text_splitters import Language, RecursiveCharacterTextSplitter

from .base_chunker import BaseChunker
from .models import Chunk, ChunkType
from .utils import ChunkUtils


class LangChainCodeChunker(BaseChunker):
    """Language-aware code chunker powered by LangChain text splitters."""

    EXTENSION_TO_LANGCHAIN_LANGUAGE: dict[str, Language] = {
        ".py": Language.PYTHON,
        ".pyi": Language.PYTHON,
        ".js": Language.JS,
        ".mjs": Language.JS,
        ".cjs": Language.JS,
        ".jsx": Language.JS,
        ".ts": Language.TS,
        ".mts": Language.TS,
        ".cts": Language.TS,
        ".tsx": Language.TS,
        ".java": Language.JAVA,
        ".kt": Language.KOTLIN,
        ".kts": Language.KOTLIN,
        ".scala": Language.SCALA,
        ".sc": Language.SCALA,
        ".go": Language.GO,
        ".rs": Language.RUST,
        ".c": Language.C,
        ".h": Language.C,
        ".cpp": Language.CPP,
        ".cc": Language.CPP,
        ".cxx": Language.CPP,
        ".hpp": Language.CPP,
        ".hxx": Language.CPP,
        ".cs": Language.CSHARP,
        ".php": Language.PHP,
        ".rb": Language.RUBY,
        ".rake": Language.RUBY,
        ".swift": Language.SWIFT,
        ".lua": Language.LUA,
        ".pl": Language.PERL,
        ".pm": Language.PERL,
        ".hs": Language.HASKELL,
        ".lhs": Language.HASKELL,
        ".ex": Language.ELIXIR,
        ".exs": Language.ELIXIR,
        ".r": Language.R,
        ".ps1": Language.POWERSHELL,
        ".psm1": Language.POWERSHELL,
        ".proto": Language.PROTO,
        ".sol": Language.SOL,
        ".cob": Language.COBOL,
        ".cbl": Language.COBOL,
        ".vb": Language.VISUALBASIC6,
        ".md": Language.MARKDOWN,
        ".mdx": Language.MARKDOWN,
        ".rmd": Language.MARKDOWN,
        ".rst": Language.RST,
        ".tex": Language.LATEX,
        ".html": Language.HTML,
        ".htm": Language.HTML,
        ".vue": Language.HTML,
        ".svelte": Language.HTML,
        ".astro": Language.HTML,
    }

    LANGUAGE_NAME_TO_LANGCHAIN_LANGUAGE: dict[str, Language] = {
        "python": Language.PYTHON,
        "javascript": Language.JS,
        "typescript": Language.TS,
        "java": Language.JAVA,
        "kotlin": Language.KOTLIN,
        "scala": Language.SCALA,
        "go": Language.GO,
        "rust": Language.RUST,
        "c": Language.C,
        "cpp": Language.CPP,
        "csharp": Language.CSHARP,
        "php": Language.PHP,
        "ruby": Language.RUBY,
        "swift": Language.SWIFT,
        "lua": Language.LUA,
        "perl": Language.PERL,
        "haskell": Language.HASKELL,
        "elixir": Language.ELIXIR,
        "r": Language.R,
        "powershell": Language.POWERSHELL,
        "proto": Language.PROTO,
        "sol": Language.SOL,
        "cobol": Language.COBOL,
        "vb": Language.VISUALBASIC6,
        "markdown": Language.MARKDOWN,
        "restructuredtext": Language.RST,
        "latex": Language.LATEX,
        "html": Language.HTML,
    }

    _SYMBOL_PATTERNS: list[tuple[re.Pattern[str], ChunkType]] = [
        (
            re.compile(
                r"^\s*(?:export\s+)?(?:default\s+)?"
                r"(?:pub(?:\([^)]*\))?\s+|abstract\s+|public\s+|private\s+|"
                r"protected\s+|internal\s+|final\s+|static\s+|open\s+|sealed\s+)*"
                r"(?:class|interface|struct|enum|trait|protocol|record|"
                r"impl|module|namespace|type)\s+([A-Za-z_][A-Za-z0-9_]*)",
                re.MULTILINE,
            ),
            ChunkType.CLASS,
        ),
        (
            re.compile(
                r"^\s*(?:export\s+)?(?:default\s+)?"
                r"(?:pub(?:\([^)]*\))?\s+|public\s+|private\s+|protected\s+|"
                r"internal\s+|static\s+|override\s+|async\s+)*"
                r"(?:function\*?|fn|func|def|fun|sub|proc)\s+"
                r"([A-Za-z_][A-Za-z0-9_]*)",
                re.MULTILINE,
            ),
            ChunkType.FUNCTION,
        ),
        (
            re.compile(
                r"^\s*(?:export\s+)?(?:const|let|var)\s+"
                r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:async\s+)?"
                r"(?:\([^)]*\)|[A-Za-z_][A-Za-z0-9_]*)\s*=>",
                re.MULTILINE,
            ),
            ChunkType.FUNCTION,
        ),
        (
            re.compile(
                r"^\s*(?:CREATE\s+(?:OR\s+REPLACE\s+)?"
                r"(?:TABLE|VIEW|FUNCTION|PROCEDURE|INDEX))\s+"
                r"(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z0-9_.`\"]+)",
                re.MULTILINE | re.IGNORECASE,
            ),
            ChunkType.CLASS,
        ),
        (
            re.compile(
                r"^\s*(?:resource|data|module|variable|output)\s+\"([^\"]+)\"",
                re.MULTILINE,
            ),
            ChunkType.CLASS,
        ),
        (
            re.compile(r"^#{1,3}\s+(.+?)\s*$", re.MULTILINE),
            ChunkType.TEXT,
        ),
    ]

    def __init__(
        self,
        *,
        extension: str | None = None,
        language_name: str | None = None,
        chunk_size: int = 1400,
        chunk_overlap: int = 200,
    ) -> None:
        self.extension = extension.lower() if extension else None
        self.language_name = language_name.lower() if language_name else None
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.splitter = self._build_splitter()

    def _build_splitter(self) -> RecursiveCharacterTextSplitter:
        lc_language = None
        if self.extension:
            lc_language = self.EXTENSION_TO_LANGCHAIN_LANGUAGE.get(self.extension)
        if lc_language is None and self.language_name:
            lc_language = self.LANGUAGE_NAME_TO_LANGCHAIN_LANGUAGE.get(
                self.language_name
            )

        if lc_language is not None:
            return RecursiveCharacterTextSplitter.from_language(
                language=lc_language,
                chunk_size=self.chunk_size,
                chunk_overlap=self.chunk_overlap,
            )

        return RecursiveCharacterTextSplitter(
            separators=[
                "\n\n",
                "\nclass ",
                "\nfunction ",
                "\nfunc ",
                "\nfn ",
                "\ndef ",
                "\n#",
                "\n",
                " ",
                "",
            ],
            chunk_size=self.chunk_size,
            chunk_overlap=self.chunk_overlap,
        )

    def chunk(self, text: str) -> list[Chunk]:
        if not text.strip():
            return []

        raw_chunks = [c for c in self.splitter.split_text(text) if c.strip()]
        if not raw_chunks:
            return []

        chunks: list[Chunk] = []
        search_cursor = 0

        for idx, content in enumerate(raw_chunks):
            start_offset = text.find(content, search_cursor)
            if start_offset == -1:
                # Overlap can cause a small backward offset
                back_cursor = max(0, search_cursor - self.chunk_overlap - 50)
                start_offset = text.find(content, back_cursor)
            if start_offset == -1:
                start_offset = search_cursor

            start_line = text[:start_offset].count("\n") + 1
            line_count = ChunkUtils.line_count(content)
            end_line = max(start_line, start_line + line_count - 1)

            search_cursor = max(
                search_cursor, start_offset + max(1, len(content) - self.chunk_overlap)
            )

            chunk_type, symbol_name = self._detect_symbol(content)

            chunks.append(
                Chunk(
                    chunk_index=idx,
                    chunk_type=chunk_type,
                    symbol_name=symbol_name[:512] if symbol_name else None,
                    content=content,
                    start_line=start_line,
                    end_line=end_line,
                    token_count=ChunkUtils.estimate_tokens(content),
                    content_hash=ChunkUtils.content_hash(content),
                )
            )

        return chunks

    @classmethod
    def _detect_symbol(cls, content: str) -> tuple[ChunkType, str | None]:
        for pattern, chunk_type in cls._SYMBOL_PATTERNS:
            match = pattern.search(content)
            if match:
                return chunk_type, match.group(1).strip()

        stripped = content.lstrip()
        if stripped.startswith(
            ("import ", "from ", "use ", "require(", "#include", "using ")
        ):
            return ChunkType.IMPORTS, "__imports__"

        return ChunkType.TEXT, None
