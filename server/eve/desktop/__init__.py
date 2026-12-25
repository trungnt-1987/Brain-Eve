# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Eve for Windows: what the server does for the window that started it (ADR 0029).

Nothing here runs on a Docker install: ``CoreState.desktop`` stays ``None`` and every address
under ``/api/desktop`` answers 404.
"""
