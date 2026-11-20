# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""A tiny stand-in for Ollama's HTTP API, used only by the E2E tests (EVE-054).

The real Ollama host (EVE-064) is not ready, so the chat flow is exercised against this
deterministic server: ``/api/tags`` lists one model and ``/api/chat`` streams back
``"Eve E2E: <last user message>"`` as NDJSON in a few chunks. Binds to 127.0.0.1 only.
"""

from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

MODEL = os.environ.get("EVE_OLLAMA_MODEL", "qwen3:4b")


class Handler(BaseHTTPRequestHandler):
    server_version = "fake-ollama"

    def log_message(self, fmt: str, *args: Any) -> None:  # keep test output quiet
        return

    def _json(self, status: int, body: object) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path in ("/", "/api/version"):
            self._json(200, {"version": "0.0.0-e2e"})
        elif self.path == "/api/tags":
            self._json(200, {"models": [{"name": MODEL}]})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self) -> None:
        if self.path != "/api/chat":
            self._json(404, {"error": "not found"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        last = ""
        for message in body.get("messages") or []:
            if message.get("role") == "user":
                last = str(message.get("content") or "")
        reply = f"Eve E2E: {last.strip()[:200]}"
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        step = max(1, len(reply) // 3)
        for i in range(0, len(reply), step):
            chunk = {"message": {"role": "assistant", "content": reply[i : i + step]}}
            self.wfile.write(json.dumps(chunk).encode() + b"\n")
            self.wfile.flush()
        done = {"done": True, "done_reason": "stop", "prompt_eval_count": 10, "eval_count": 5}
        self.wfile.write(json.dumps(done).encode() + b"\n")


def main() -> None:
    port = int(os.environ.get("FAKE_OLLAMA_PORT", "11434"))
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
