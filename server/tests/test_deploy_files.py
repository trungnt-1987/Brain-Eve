# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""What the Docker files promise: bounded logs, and what the web front may compress."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"


def test_every_service_has_bounded_logs_and_only_the_owner_limits_eve() -> None:
    compose = yaml.safe_load((DEPLOY / "docker-compose.yml").read_text(encoding="utf-8"))
    for name, service in compose["services"].items():
        options = service.get("logging", {}).get("options", {})
        assert options == {"max-size": "10m", "max-file": "3"}, name
    server = compose["services"]["eve-server"]
    assert server["pids_limit"] == "${EVE_SERVER_PIDS:-2048}"
    # 0 = none: Eve is never ended in the middle of work by a limit nobody chose.
    assert server["mem_limit"] == "${EVE_SERVER_MEMORY:-0}"
    assert server["cpus"] == "${EVE_SERVER_CPUS:-0}"


def test_the_web_front_never_compresses_streams_or_the_csrf_token() -> None:
    text = (DEPLOY / "docker" / "nginx.conf").read_text(encoding="utf-8")
    assert re.search(r"^    gzip_static on;$", text, re.M)
    blocks = dict(re.findall(r"^    location (.+?) \{\n(.*?)^    \}$", text, re.M | re.S))
    on = [name for name, body in blocks.items() if re.search(r"^\s*gzip on;", body, re.M)]
    assert on == ["/api/"]
    assert re.findall(r"^\s*gzip_types (.+);", text, re.M) == ["application/json"]
    auth = next(name for name in blocks if name.startswith("~") and "auth/" in name)
    rule = re.compile(auth.removeprefix("~").strip().strip('"'))
    assert rule.match("/api/auth/session")
    assert rule.match("/api/b/abcd1234/auth/session")
    assert not rule.match("/api/chats")
