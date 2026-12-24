# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Eve's web pages served by the server itself, for the Windows app (trial, 24/12/2026).

On Linux nginx serves the pages (``deploy/docker/nginx.conf``). The Windows app has no nginx,
so with ``EVE_WEB_DIR`` set the server answers them with the same headers and cache rules. Only
files inside that folder are ever sent, and an unknown API address stays a 404.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response

_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:;"
    " font-src 'self'; connect-src 'self'; media-src 'self' blob:; object-src 'none';"
    " base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
_HEADERS = {
    "Content-Security-Policy": _CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(self), geolocation=(), payment=()",
}
#: By name, never from the Windows registry: another program can change ``.js`` there.
_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".webmanifest": "application/manifest+json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".txt": "text/plain; charset=utf-8",
}
#: Never answered with the start page: these belong to the API.
_API = ("api", "webhooks", "ws", "privacy")


def _cache(path: str) -> str:
    if path.startswith("assets/"):
        return "public, max-age=31536000, immutable"  # the name changes with the content
    if path.startswith("app-icons/"):
        return "public, max-age=86400"
    return "no-store" if path == "version.json" else "no-cache"


def install_web_files(app: FastAPI, folder: Path) -> None:
    """Answer every address no API route took with a file of ``folder`` or the start page."""
    root = folder.resolve(strict=True)

    @app.get("/{path:path}", include_in_schema=False)
    def web_file(path: str, request: Request) -> Response:
        if path.split("/", 1)[0] in _API:
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        name = path
        target = _inside(root, path)
        if target is None:
            if path.startswith(("assets/", "app-icons/")):
                return Response(status_code=404)
            name, target = "index.html", root / "index.html"
        return FileResponse(
            target,
            media_type=_TYPES.get(target.suffix.lower(), "application/octet-stream"),
            headers={**_HEADERS, "Cache-Control": _cache(name)},
        )


def _inside(root: Path, path: str) -> Path | None:
    """The file ``path`` names inside ``root``; ``None`` for anything else."""
    # A colon names a drive or an alternate stream on Windows, a backslash is a separator.
    if not path or any(ch in path for ch in ":\\\0"):
        return None
    try:
        target = (root / path).resolve()
    except (OSError, ValueError):
        return None
    return target if target.is_relative_to(root) and target.is_file() else None
