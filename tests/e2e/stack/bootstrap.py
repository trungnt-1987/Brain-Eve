# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Prepare a throw-away Eve data folder for the Playwright E2E run (EVE-054).

Creates the master key, migrates the core database (ADR 0012: the account is shared by every
Brain; the server makes "Bộ não chính" on first start) and enrols a test owner. The TOTP secret
is written to ``<data_dir>/e2e-owner.json`` (mode 600) so the browser test can compute
codes. Never point this at a real data folder: it refuses when the folder already holds
a database.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def main() -> int:
    from eve.core import migrate
    from eve.core.config import get_settings
    from eve.core.db import Database
    from eve.security import vault
    from eve.security.vault import Vault
    from eve.state import CoreState

    settings = get_settings()
    data_dir = Path(settings.data_dir).resolve()
    if ".e2e" not in data_dir.parts and not data_dir.name.startswith("e2e"):
        print(f"refusing: {data_dir} does not look like an E2E folder", file=sys.stderr)
        return 2
    data_dir.mkdir(parents=True, exist_ok=True)
    key_file = settings.resolved_master_key_file
    if any(data_dir.glob("*.db")):
        print(f"refusing: {data_dir} already holds a database", file=sys.stderr)
        return 2
    key_file.parent.mkdir(parents=True, exist_ok=True)
    if not key_file.exists():
        vault.init_master_key(key_file)
    migrate.upgrade(settings.resolved_database_url, tree="core")

    username = os.environ.get("EVE_E2E_USERNAME", "owner")
    password = os.environ["EVE_E2E_PASSWORD"]
    core = CoreState.build(
        settings, Database(settings.resolved_database_url), Vault.from_file(key_file)
    )
    try:
        enrollment = core.auth.create_owner(username, password)
    finally:
        core.db.dispose()
    out = data_dir / "e2e-owner.json"
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"username": enrollment.username, "totp_secret": enrollment.totp_secret}, fh)
    print(f"e2e owner ready in {data_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
