# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Encrypted, content-addressed bytes of revisions and candidates (5H, M0).

Like ma_nguon-mau (``state/improvement/<sha256(brain)>/<sha256>.enc``), every Brain's blobs
sit in one server folder: ``<data>/improvement/<sha256(Brain id)>/<sha256>.enc``, the exact
bytes (CRLF kept), base64 inside a Fernet token of the server key (the master key, like
ma_nguon-mau's secrets store). A reader decrypts and checks the SHA-256 again; a missing or
damaged blob is "unavailable", never rebuilt from a live file that may have changed. The
folder is outside every vault (no git) and inside backups (``core/improvement/``);
``eve keys rotate`` re-encrypts it with the master key.
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
import tempfile
from collections.abc import Callable
from pathlib import Path

from eve.core import hostos
from eve.core.errors import EveError
from eve.security.vault import Vault

MAX_BYTES = 1_048_576
_HASH = re.compile(r"^[0-9a-f]{64}$")


class BlobUnavailableError(EveError):
    status_code = 409
    code = "improvement_blob_unavailable"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def brain_folder(root: Path, brain_id: str) -> Path:
    """The folder of one Brain's blobs under the shared ``improvement`` folder."""
    return root / hashlib.sha256(brain_id.encode("utf-8")).hexdigest()


class Blobs:
    def __init__(self, root: Path, brain_id: str, vault: Vault) -> None:
        self.folder = brain_folder(root, brain_id)
        self.vault = vault

    def _path(self, digest: str) -> Path:
        if not _HASH.match(digest):
            raise BlobUnavailableError("bad blob name")
        return self.folder / f"{digest}.enc"

    def write(self, data: bytes) -> str:
        if len(data) > MAX_BYTES:
            raise EveError("too large to keep (1 MB at most)")
        digest = sha256(data)
        path = self._path(digest)
        if path.is_file():
            return digest
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        token = self.vault.encrypt(base64.b64encode(data).decode("ascii"))
        fd, tmp = tempfile.mkstemp(dir=self.folder, prefix=".tmp-", suffix=".enc")
        try:
            with os.fdopen(fd, "w", encoding="ascii") as handle:
                handle.write(token)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp, 0o600)
            hostos.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        return digest

    def read(self, digest: str) -> bytes:
        path = self._path(digest)
        try:
            if path.is_symlink():
                raise BlobUnavailableError()
            token = path.read_text(encoding="ascii")
            data = base64.b64decode(self.vault.decrypt(token), validate=True)
        except BlobUnavailableError:
            raise
        except Exception as exc:  # missing, damaged or another key: never guessed
            raise BlobUnavailableError() from exc
        if sha256(data) != digest:
            raise BlobUnavailableError("blob does not match its hash")
        return data

    def text(self, digest: str) -> str:
        return self.read(digest).decode("utf-8")

    def rotate(self, transform: Callable[[str], str]) -> int:
        """Re-encrypt every blob with ``transform`` (``eve keys rotate``): no file stays
        under a retired key. Each file is replaced atomically; a file that cannot be read
        stops the rotation before the old key is dropped."""
        done = 0
        if not self.folder.is_dir():
            return 0
        for path in sorted(self.folder.glob("*.enc")):
            if path.is_symlink() or not _HASH.match(path.stem):
                continue
            token = transform(path.read_text(encoding="ascii"))
            fd, tmp = tempfile.mkstemp(dir=self.folder, prefix=".tmp-", suffix=".enc")
            try:
                with os.fdopen(fd, "w", encoding="ascii") as handle:
                    handle.write(token)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.chmod(tmp, 0o600)
                hostos.replace(tmp, path)
            except BaseException:
                Path(tmp).unlink(missing_ok=True)
                raise
            done += 1
        return done


def rotate_all(root: Path, transform: Callable[[str], str]) -> int:
    """Re-encrypt every Brain's blobs under ``root`` (the master key changed)."""
    if not root.is_dir() or root.is_symlink():
        return 0
    done = 0
    for folder in sorted(root.iterdir()):
        if folder.is_dir() and not folder.is_symlink() and _HASH.match(folder.name):
            blobs = Blobs.__new__(Blobs)
            blobs.folder = folder
            done += blobs.rotate(transform)
    return done
