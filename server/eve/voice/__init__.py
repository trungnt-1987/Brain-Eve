# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Voice (v0.0.3 Đợt 5, 5E): speech to text for the chat box and reading answers aloud.

Speech to text tries the owner's connected cards in a fixed order (ChatGPT sign-in, then the
OpenAI, Groq and Gemini keys). Reading aloud is the browser's own voice by default; FPT.AI (a
Vietnamese text-to-speech service, its own key) and Piper (an open voice that runs inside the
server, no account) are the other choices. Recordings live in memory for one request only and
are never written to disk; the audit log names the step, never the words. Written for Eve.
"""
