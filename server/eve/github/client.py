# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A read-only client of the GitHub API (v0.1.0).

Only ``GET`` on a short list of paths, to one fixed address. The token goes in the
``Authorization`` header of requests to ``api.github.com`` and nowhere else: the zip of a
repository is a redirect to another host, which is followed by hand (https, a GitHub download
host, a public address) and asked for without the token.
"""

from __future__ import annotations

import re
import socket
import time
from collections.abc import Callable
from typing import Any, BinaryIO
from urllib.parse import urlsplit

import httpx

from eve.core.errors import EveError
from eve.core.tls import shared_tls
from eve.tools.web import ip_allowed

API = "https://api.github.com"
USER_AGENT = "Eve-One"
TIMEOUT = 20.0
#: Whole time for one repository download, and the most bytes taken from it.
DOWNLOAD_SECONDS = 120.0
DOWNLOAD_MAX = 100 * 1024 * 1024
REPO_MAX_KB = 150 * 1024
PAGES = 3
OWNER = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
NAME = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$")
_DOWNLOAD_HOSTS = ("codeload.github.com", ".githubusercontent.com")
_ALLOWED = (
    re.compile(r"^/user$"),
    re.compile(r"^/user/repos$"),
    re.compile(r"^/repos/[^/]+/[^/]+$"),
    re.compile(r"^/repos/[^/]+/[^/]+/branches$"),
    re.compile(r"^/repos/[^/]+/[^/]+/zipball(/[^?#]*)?$"),
)


class GitHubError(EveError):
    """GitHub refused or could not be reached. ``http_status`` is GitHub's own answer, or 0."""

    code = "github_error"
    status_code = 502

    def __init__(self, message: str, *, http_status: int = 0, **details: Any) -> None:
        super().__init__(message, **details)
        self.http_status = http_status


def valid_repo(owner: str, name: str) -> bool:
    return bool(OWNER.match(owner or "") and NAME.match(name or "") and name not in {".", ".."})


def _download_host(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(
        host == suffix or (suffix.startswith(".") and host.endswith(suffix))
        for suffix in _DOWNLOAD_HOSTS
    )


class GitHubClient:
    def __init__(
        self,
        token: Callable[[], str],
        *,
        transport: httpx.BaseTransport | None = None,
        resolver: Callable[[str], list[str]] | None = None,
        base: str = API,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._token = token
        self._transport = transport
        self._resolver = resolver or _resolve
        self._base = base.rstrip("/")
        self._clock = clock

    def _client(self) -> httpx.Client:
        return httpx.Client(
            transport=self._transport, timeout=TIMEOUT, follow_redirects=False, verify=shared_tls()
        )

    def _headers(self, token: str | None) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": USER_AGENT,
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    @staticmethod
    def _fail(response: httpx.Response) -> GitHubError:
        try:
            message = str(response.json().get("message") or "")[:200]
        except (ValueError, AttributeError):
            message = ""
        status = response.status_code
        if status == 401:
            return GitHubError("GitHub rejected the token", http_status=status)
        if status == 403 and response.headers.get("x-ratelimit-remaining") == "0":
            return GitHubError("GitHub rate limit reached, try later", http_status=status)
        if status in (403, 404):
            return GitHubError(
                message or "GitHub does not allow this, or it does not exist", http_status=status
            )
        return GitHubError(message or f"GitHub answered {status}", http_status=status)

    def _get(
        self, path: str, params: dict[str, Any] | None = None, *, token: str | None = None
    ) -> Any:
        if not any(p.match(path) for p in _ALLOWED):
            raise GitHubError("this GitHub address is not allowed")
        used = self._token() if token is None else token
        try:
            with self._client() as http:
                response = http.get(
                    f"{self._base}{path}", params=params, headers=self._headers(used)
                )
        except httpx.HTTPError as exc:
            raise GitHubError("cannot reach GitHub") from exc
        if response.status_code != 200:
            raise self._fail(response)
        try:
            return response.json()
        except ValueError as exc:
            raise GitHubError("GitHub sent something unreadable") from exc

    def user(self, token: str | None = None) -> dict[str, Any]:
        data = self._get("/user", token=token)
        if not isinstance(data, dict) or not data.get("login"):
            raise GitHubError("GitHub did not say who this token is")
        return data

    def repos(self) -> list[dict[str, Any]]:
        """The owner's repositories, most recently pushed first (three pages at most)."""
        out: list[dict[str, Any]] = []
        for page in range(1, PAGES + 1):
            batch = self._get(
                "/user/repos",
                {
                    "per_page": 100,
                    "page": page,
                    "sort": "pushed",
                    "affiliation": "owner,collaborator,organization_member",
                },
            )
            if not isinstance(batch, list):
                break
            out.extend(r for r in batch if isinstance(r, dict))
            if len(batch) < 100:
                break
        return out

    def repo(self, owner: str, name: str) -> dict[str, Any]:
        if not valid_repo(owner, name):
            raise GitHubError("not a repository name")
        data = self._get(f"/repos/{owner}/{name}")
        if not isinstance(data, dict):
            raise GitHubError("GitHub sent something unreadable")
        return data

    def zipball(self, owner: str, name: str, ref: str, out: BinaryIO) -> int:
        """Write the zip of ``ref`` into ``out``; returns the bytes written."""
        if not valid_repo(owner, name) or (ref and not REF.match(ref)):
            raise GitHubError("not a repository or branch name")
        path = f"/repos/{owner}/{name}/zipball" + (f"/{ref}" if ref else "")
        started = self._clock()
        try:
            with self._client() as http:
                first = http.get(f"{self._base}{path}", headers=self._headers(self._token()))
                if first.status_code not in (301, 302, 303, 307, 308):
                    raise self._fail(first)
                url = first.headers.get("location", "")
                self._check_download(url)
                with http.stream("GET", url, headers=self._headers(None)) as response:
                    if response.status_code != 200:
                        raise self._fail(response)
                    total = 0
                    for chunk in response.iter_bytes(64 * 1024):
                        total += len(chunk)
                        if total > DOWNLOAD_MAX:
                            raise GitHubError("the repository is too large to read here")
                        if self._clock() - started > DOWNLOAD_SECONDS:
                            raise GitHubError("downloading the repository took too long")
                        out.write(chunk)
                    return total
        except httpx.HTTPError as exc:
            raise GitHubError("cannot reach GitHub") from exc

    def _check_download(self, url: str) -> None:
        if not _download_host(url):
            raise GitHubError("GitHub sent the download somewhere Eve does not follow")
        host = urlsplit(url).hostname or ""
        addresses = self._resolver(host)
        if not addresses or not all(ip_allowed(a) for a in addresses):
            raise GitHubError("GitHub sent the download somewhere Eve does not follow")


def _resolve(host: str) -> list[str]:
    try:
        return sorted({str(info[4][0]) for info in socket.getaddrinfo(host, 443)})
    except OSError:
        return []
