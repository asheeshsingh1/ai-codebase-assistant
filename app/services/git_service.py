from __future__ import annotations

import shutil
from pathlib import Path
from urllib.parse import urlparse

from git import GitCommandError, InvalidGitRepositoryError, Repo

from app.services.repository.exceptions import (
    InvalidRepositoryUrlError,
    RepositoryCloneError,
)


class GitService:
    """Handles safe, non-interactive shallow cloning of Git repositories."""

    ALLOWED_SCHEMES = {"http", "https"}

    def validate_url(self, git_url: str) -> str:
        cleaned = git_url.strip()
        parsed = urlparse(cleaned)

        if parsed.scheme.lower() not in self.ALLOWED_SCHEMES or not parsed.netloc:
            raise InvalidRepositoryUrlError(
                "Only HTTP/HTTPS Git repository URLs are supported."
            )

        path = parsed.path.strip("/")
        if not path or "/" not in path:
            raise InvalidRepositoryUrlError(
                "Repository URL must include both owner and repository name."
            )

        return cleaned

    def clone(
        self,
        git_url: str,
        destination: Path,
        *,
        branch: str | None = None,
    ) -> str:
        cleaned_url = self.validate_url(git_url)

        if destination.exists():
            shutil.rmtree(destination, ignore_errors=True)

        destination.parent.mkdir(parents=True, exist_ok=True)

        clone_kwargs: dict = {
            "depth": 1,
            "env": {
                "GIT_TERMINAL_PROMPT": "0",
                "GIT_ASKPASS": "echo",
            },
        }
        if branch and branch.strip():
            clone_kwargs["branch"] = branch.strip()

        try:
            repo = Repo.clone_from(cleaned_url, destination, **clone_kwargs)
            try:
                return repo.active_branch.name
            except TypeError:
                return branch.strip() if branch and branch.strip() else "main"
        except (GitCommandError, InvalidGitRepositoryError) as exc:
            shutil.rmtree(destination, ignore_errors=True)
            stderr = getattr(exc, "stderr", "") or str(exc)
            lower = stderr.lower()
            if "not found" in lower or "does not exist" in lower or "404" in lower:
                raise RepositoryCloneError(
                    "Git repository was not found or is private."
                ) from exc
            if (
                "authentication" in lower
                or "could not read username" in lower
                or "403" in lower
            ):
                raise RepositoryCloneError(
                    "Repository requires authentication. Only public HTTP/HTTPS "
                    "repositories are supported without credentials."
                ) from exc
            if "remote branch" in lower or "not found in upstream" in lower:
                raise RepositoryCloneError(
                    f"Branch '{branch}' was not found in repository."
                ) from exc
            raise RepositoryCloneError(
                f"Failed to clone repository: {stderr.strip()}"
            ) from exc
        except Exception as exc:
            shutil.rmtree(destination, ignore_errors=True)
            raise RepositoryCloneError(f"Failed to clone repository: {exc}") from exc
