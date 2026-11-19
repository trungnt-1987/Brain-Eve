# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Fernet encryption with a master key kept apart from the data (ISO 27001 A.8.24, SEC-03).

The key file holds one Fernet key per line, newest first. Encryption uses the first key;
decryption tries all of them, so a rotation never loses data. Back the key file up
separately from ``data/`` (see docs/security/khoa-chu-va-sao-luu.md): a backup of the
database alone cannot be decrypted, and losing the key means losing every secret.
"""

from __future__ import annotations

import logging
import os
import stat
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from eve.core.errors import ConfigurationError, EveError

logger = logging.getLogger("eve.security.vault")

KEY_FILE_MODE = 0o600
KEY_DIR_MODE = 0o700


class VaultError(EveError):
    """Ciphertext cannot be decrypted with any known key."""

    status_code = 500
    code = "vault_error"


def _check_permissions(path: Path) -> None:
    if os.name != "posix":
        return
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise ConfigurationError(
            f"master key file {path} is readable by group/others (mode {mode:o}); "
            "run: chmod 600 <file>"
        )


def _write_keys(path: Path, keys: list[bytes]) -> None:
    path.parent.mkdir(mode=KEY_DIR_MODE, parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, KEY_FILE_MODE)
    with os.fdopen(fd, "wb") as handle:
        handle.write(b"\n".join(keys) + b"\n")
    os.replace(tmp, path)
    if os.name == "posix":
        path.chmod(KEY_FILE_MODE)


def read_master_keys(path: Path) -> list[bytes]:
    """Read and validate the key file."""
    if not path.is_file():
        raise ConfigurationError(f"master key file {path} not found; create it with: eve keys init")
    _check_permissions(path)
    keys = [line.strip() for line in path.read_bytes().splitlines() if line.strip()]
    if not keys:
        raise ConfigurationError(f"master key file {path} is empty")
    for key in keys:
        try:
            Fernet(key)
        except ValueError as exc:
            raise ConfigurationError(f"master key file {path} holds an invalid key") from exc
    return keys


def init_master_key(path: Path) -> None:
    """Create a new key file. Refuses to overwrite an existing one."""
    if path.exists():
        raise ConfigurationError(f"master key file {path} already exists; refusing to overwrite")
    _write_keys(path, [Fernet.generate_key()])
    logger.info("master key created", extra={"path": str(path)})


def add_rotation_key(path: Path) -> int:
    """Put a new key in front. Returns how many keys the file now holds."""
    keys = [Fernet.generate_key(), *read_master_keys(path)]
    _write_keys(path, keys)
    return len(keys)


def drop_old_keys(path: Path) -> None:
    """Keep only the newest key. Call after every secret has been re-encrypted."""
    _write_keys(path, read_master_keys(path)[:1])


class Vault:
    """Encrypt and decrypt short strings with the master key(s)."""

    def __init__(self, keys: list[bytes]) -> None:
        if not keys:
            raise ConfigurationError("vault needs at least one key")
        self._fernet = MultiFernet([Fernet(k) for k in keys])

    @classmethod
    def from_file(cls, path: Path) -> Vault:
        """Load the vault from a key file."""
        return cls(read_master_keys(path))

    def encrypt(self, plaintext: str) -> str:
        """Return a Fernet token (URL-safe text) for ``plaintext``."""
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt(self, token: str) -> str:
        """Decrypt a token produced by :meth:`encrypt` with any known key."""
        try:
            return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError) as exc:
            raise VaultError("cannot decrypt value with the configured master key") from exc

    def rotate(self, token: str) -> str:
        """Re-encrypt a token under the newest key."""
        try:
            return self._fernet.rotate(token.encode("ascii")).decode("ascii")
        except (InvalidToken, ValueError) as exc:
            raise VaultError("cannot rotate value with the configured master key") from exc
