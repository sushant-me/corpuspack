"""Minimal, dependency-free GitHub client built on the `gh` CLI.

`corpuspack` deliberately does not carry an HTTP stack or an auth story of its own:
`gh` already holds the credentials, handles pagination headers and respects the
secondary rate limits. Everything here is a thin, testable wrapper.
"""

from __future__ import annotations

import json
import subprocess
from typing import Any, Callable, Iterable


class GitHubError(RuntimeError):
    pass


class GitHub:
    """Read-only GitHub access through `gh api`."""

    def __init__(self, gh: str = "gh", runner: Callable[..., Any] | None = None) -> None:
        self.gh = gh
        self._run = runner or subprocess.run

    def _exec(self, args: list[str]) -> str:
        proc = self._run([self.gh, *args], capture_output=True, text=True)
        if getattr(proc, "returncode", 1) != 0:
            raise GitHubError(f"gh {' '.join(args)} failed: {proc.stderr.strip()[:400]}")
        return proc.stdout

    def api(self, path: str) -> Any:
        out = self._exec(["api", path])
        return json.loads(out) if out.strip() else None

    def paginate(self, path: str, per_page: int = 100) -> Iterable[Any]:
        """Yield items across pages until a short page is returned."""
        page = 1
        sep = "&" if "?" in path else "?"
        while True:
            chunk = self.api(f"{path}{sep}per_page={per_page}&page={page}") or []
            yield from chunk
            if len(chunk) < per_page:
                return
            page += 1

    # -- domain helpers -------------------------------------------------

    def repo(self, owner: str, name: str) -> dict:
        return self.api(f"repos/{owner}/{name}") or {}

    def languages(self, owner: str, name: str) -> dict:
        return self.api(f"repos/{owner}/{name}/languages") or {}

    def pulls(self, owner: str, name: str) -> list[dict]:
        """Every pull request, fully expanded (stats and merge metadata)."""
        out: list[dict] = []
        for pr in self.paginate(f"repos/{owner}/{name}/pulls?state=all"):
            detail = self.api(f"repos/{owner}/{name}/pulls/{pr['number']}") or pr
            out.append(detail)
        return out

    def reviews(self, owner: str, name: str, number: int) -> list[dict]:
        return list(self.paginate(f"repos/{owner}/{name}/pulls/{number}/reviews"))

    def review_comments(self, owner: str, name: str, number: int) -> list[dict]:
        return list(self.paginate(f"repos/{owner}/{name}/pulls/{number}/comments"))
