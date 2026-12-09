from __future__ import annotations

import hashlib
from pathlib import Path


class FileScanner:
    """Scans a cloned repository for supported source, config, and doc files."""

    MAX_FILE_SIZE_BYTES = 1_000_000  # 1 MB per file

    IGNORE_DIRS = {
        ".git",
        ".idea",
        ".vscode",
        "__pycache__",
        "node_modules",
        ".venv",
        "venv",
        ".env",
        "dist",
        "build",
        ".next",
        ".nuxt",
        ".turbo",
        "target",
        "out",
        "coverage",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".eggs",
        ".gradle",
        ".terraform",
        "Pods",
        ".dart_tool",
        "vendor",
    }

    EXTENSION_LANGUAGE_MAP = {
        # Python
        ".py": "python",
        ".pyi": "python",
        ".pyx": "python",
        # JavaScript / TypeScript / Web
        ".js": "javascript",
        ".mjs": "javascript",
        ".cjs": "javascript",
        ".jsx": "javascript",
        ".ts": "typescript",
        ".mts": "typescript",
        ".cts": "typescript",
        ".tsx": "typescript",
        ".vue": "html",
        ".svelte": "html",
        ".astro": "html",
        ".html": "html",
        ".htm": "html",
        ".css": "css",
        ".scss": "scss",
        ".sass": "scss",
        ".less": "less",
        # JVM
        ".java": "java",
        ".kt": "kotlin",
        ".kts": "kotlin",
        ".scala": "scala",
        ".sc": "scala",
        ".groovy": "groovy",
        ".gradle": "groovy",
        ".clj": "clojure",
        ".cljs": "clojure",
        ".cljc": "clojure",
        # Systems / Compiled
        ".c": "c",
        ".h": "c",
        ".cpp": "cpp",
        ".cc": "cpp",
        ".cxx": "cpp",
        ".hpp": "cpp",
        ".hxx": "cpp",
        ".go": "go",
        ".rs": "rust",
        ".zig": "zig",
        ".nim": "nim",
        ".swift": "swift",
        ".m": "objective-c",
        ".mm": "objective-c",
        ".dart": "dart",
        ".sol": "sol",
        ".cob": "cobol",
        ".cbl": "cobol",
        # .NET
        ".cs": "csharp",
        ".fs": "fsharp",
        ".fsx": "fsharp",
        ".vb": "vb",
        # Dynamic / Functional / Scientific
        ".rb": "ruby",
        ".rake": "ruby",
        ".php": "php",
        ".pl": "perl",
        ".pm": "perl",
        ".lua": "lua",
        ".r": "r",
        ".rmd": "markdown",
        ".jl": "julia",
        ".ex": "elixir",
        ".exs": "elixir",
        ".erl": "erlang",
        ".hrl": "erlang",
        ".hs": "haskell",
        ".lhs": "haskell",
        ".ml": "fsharp",
        ".mli": "fsharp",
        ".elm": "elm",
        # Shell / Scripting / IaC
        ".sh": "shell",
        ".bash": "shell",
        ".zsh": "shell",
        ".fish": "shell",
        ".ps1": "powershell",
        ".psm1": "powershell",
        ".bat": "bat",
        ".cmd": "bat",
        ".tf": "hcl",
        ".tfvars": "hcl",
        ".hcl": "hcl",
        ".nix": "nix",
        ".bzl": "python",
        # Query / Schema / IDL
        ".sql": "sql",
        ".psql": "sql",
        ".graphql": "graphql",
        ".gql": "graphql",
        ".proto": "proto",
        ".prisma": "prisma",
        # Config / Data / Docs
        ".yaml": "yaml",
        ".yml": "yaml",
        ".json": "json",
        ".jsonc": "json",
        ".json5": "json",
        ".toml": "toml",
        ".ini": "ini",
        ".cfg": "ini",
        ".conf": "ini",
        ".xml": "xml",
        ".svg": "xml",
        ".md": "markdown",
        ".mdx": "markdown",
        ".rst": "restructuredtext",
        ".tex": "latex",
        ".txt": "text",
    }

    FILENAME_LANGUAGE_MAP = {
        "dockerfile": "dockerfile",
        "containerfile": "dockerfile",
        "makefile": "makefile",
        "gnumakefile": "makefile",
        "justfile": "makefile",
        "rakefile": "ruby",
        "gemfile": "ruby",
        "procfile": "yaml",
        "vagrantfile": "ruby",
        "jenkinsfile": "groovy",
        "cmakelists.txt": "cmake",
        "build": "python",
        "build.bazel": "python",
        "workspace": "python",
        ".env.example": "ini",
        ".flake8": "ini",
        ".editorconfig": "ini",
    }

    ALLOWED_EXTENSIONS = set(EXTENSION_LANGUAGE_MAP.keys())

    def scan(self, repository_path: Path) -> list[dict]:
        if not repository_path.exists() or not repository_path.is_dir():
            return []

        root_resolved = repository_path.resolve()
        files: list[dict] = []

        for file_path in sorted(repository_path.rglob("*")):
            if file_path.is_symlink() or not file_path.is_file():
                continue

            if self._should_ignore(file_path, repository_path):
                continue

            try:
                resolved = file_path.resolve()
                if not resolved.is_relative_to(root_resolved):
                    continue
                size = file_path.stat().st_size
            except OSError:
                continue

            if size == 0 or size > self.MAX_FILE_SIZE_BYTES:
                continue

            language = self._detect_language(file_path)
            if language is None:
                continue

            if self._is_binary(file_path):
                continue

            extension = file_path.suffix.lower() or file_path.name.lower()

            files.append(
                {
                    "relative_path": str(file_path.relative_to(repository_path)),
                    "extension": extension,
                    "language": language,
                    "size": size,
                    "checksum": self._calculate_checksum(file_path),
                }
            )

        return files

    def _detect_language(self, file_path: Path) -> str | None:
        name_lower = file_path.name.lower()
        if name_lower in self.FILENAME_LANGUAGE_MAP:
            return self.FILENAME_LANGUAGE_MAP[name_lower]

        if name_lower.startswith("dockerfile."):
            return "dockerfile"

        extension = file_path.suffix.lower()
        return self.EXTENSION_LANGUAGE_MAP.get(extension)

    def _should_ignore(self, file_path: Path, repository_path: Path) -> bool:
        try:
            rel_parts = file_path.relative_to(repository_path).parts
        except ValueError:
            return True

        return any(
            part in self.IGNORE_DIRS or part.endswith(".egg-info")
            for part in rel_parts[:-1]
        )

    @staticmethod
    def _is_binary(file_path: Path) -> bool:
        try:
            with open(file_path, "rb") as f:
                sample = f.read(8192)
            return b"\x00" in sample
        except OSError:
            return True

    def _calculate_checksum(self, file_path: Path) -> str:
        sha = hashlib.sha256()

        with open(file_path, "rb") as f:
            while chunk := f.read(8192):
                sha.update(chunk)

        return sha.hexdigest()
