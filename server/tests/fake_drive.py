# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A fake Google Drive for the tests of Google Docs (v0.1.35)."""

from __future__ import annotations

import httpx

from tests.test_gworkspace import Google


class Drive(Google):
    """Google's token endpoint plus a Drive that records every call."""

    def __init__(self) -> None:
        super().__init__()
        self.requests: list[httpx.Request] = []
        self.folder: str | None = None
        self.fail: dict[str, tuple[int, str]] = {}
        self.stale_once = False

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "www.googleapis.com":
            return super().handle(request)
        self.requests.append(request)
        path = request.url.path
        kind = (
            "folder_find"
            if request.method == "GET"
            else "upload"
            if path.startswith("/upload/")
            else "share"
            if path.endswith("/permissions")
            else "folder_make"
        )
        if self.stale_once:
            self.stale_once = False
            return httpx.Response(401, json={"error": {"message": "stale"}})
        if kind in self.fail:
            code, text = self.fail[kind]
            return httpx.Response(code, text=text)
        if kind == "folder_find":
            return httpx.Response(200, json={"files": [{"id": self.folder}] if self.folder else []})
        if kind == "folder_make":
            self.folder = "F" * 20
            return httpx.Response(200, json={"id": self.folder})
        if kind == "upload":
            return httpx.Response(200, json={"id": "D" * 30})
        return httpx.Response(200, json={"id": "P" * 12})
