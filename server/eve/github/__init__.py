# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""One GitHub connection for Eve (v0.1.0, F10) and reading a repository in a chat.

The token lives in the same slot as the GitHub backup (``sync.github.token``): connect once,
both use it. Reading is a snapshot (zip) of one repository, unpacked into a store of its own;
nothing here can write to GitHub."""
