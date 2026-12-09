from __future__ import annotations


class RepositoryError(Exception):
    """Base exception for repository operations."""


class RepositoryNotFoundError(RepositoryError):
    """Raised when a repository cannot be found."""


class RepositoryAlreadyExistsError(RepositoryError):
    """Raised when a repository with the same Git URL already exists."""


class InvalidRepositoryUrlError(RepositoryError):
    """Raised when the supplied Git URL is invalid or unsupported."""


class RepositoryCloneError(RepositoryError):
    """Raised when cloning a Git repository fails."""


class RepositoryIndexingError(RepositoryError):
    """Raised when scanning or chunking a repository fails."""
