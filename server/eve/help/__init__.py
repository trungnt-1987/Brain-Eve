# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Eve's own user guide, searched when a person asks about Eve (v0.1.0, "Hỏi Eve về chính Eve").

See :mod:`eve.help.docs`. The guide files live in ``tai-lieu/`` inside the source tree, are
copied into the Docker image, and are read-only: they never pass through the Brain's store, so
they cannot show up in notes, the graph, Files, search, backups or the GitHub sync.
"""
