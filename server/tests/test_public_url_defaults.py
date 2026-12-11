# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""v0.1.0: no .env lines for push on Safari or OAuth MCP servers once EVE_PUBLIC_URL is set."""

from __future__ import annotations

from eve.core.config import Settings


def test_push_subject_and_mcp_callback_follow_the_public_url(settings: Settings) -> None:
    bare = settings.model_copy(
        update={"public_url": None, "push_subject": None, "mcp_oauth_redirect_url": None}
    )
    assert bare.resolved_push_subject is None
    assert bare.resolved_mcp_oauth_redirect_url is None
    public = bare.model_copy(update={"public_url": "https://eve.example.com"})
    assert public.resolved_push_subject == "https://eve.example.com"
    assert (
        public.resolved_mcp_oauth_redirect_url == "https://eve.example.com/api/mcp/oauth/callback"
    )
    own = public.model_copy(
        update={
            "push_subject": "mailto:owner@example.com",
            "mcp_oauth_redirect_url": "https://other.example.com/api/mcp/oauth/callback",
        }
    )
    assert own.resolved_push_subject == "mailto:owner@example.com"
    assert own.resolved_mcp_oauth_redirect_url == "https://other.example.com/api/mcp/oauth/callback"
