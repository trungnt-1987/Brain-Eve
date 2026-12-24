# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Password-sealed files for the "Toàn bộ" Brain export (round 8 Z2).

A ``.eve-brain`` file is a .zip sealed with a password the owner types at export time. Only Eve
opens it again (on import, with the same password).

Layout::

    b"EVEBRAIN" | version (1 byte) | header length (4 bytes, big endian) | header (JSON)
    then records: ciphertext length (4 bytes, big endian) | AES-256-GCM ciphertext

* The key comes from the password with scrypt (n = 2^17, r = 8, p = 1, 16-byte random salt);
  a file asking for more is refused.
* The plain file is cut into 1 MiB chunks. Chunk ``i`` uses the nonce ``prefix (7 bytes) |
  i (4 bytes) | last (1 byte)`` and the whole header as associated data, so chunks cannot be
  reordered, dropped, cut off at the end or moved to another file.
* A wrong password and a damaged file give the same :class:`SealedError` (``wrong_password``):
  AES-GCM cannot tell them apart, and the answer tells an attacker nothing.

Only the ``cryptography`` library Eve already uses is needed (no new dependency).
"""

from __future__ import annotations

import base64
import json
import os
import struct
import threading
from pathlib import Path
from typing import BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from eve.core import hostos
from eve.core.errors import EveError

MAGIC = b"EVEBRAIN"
VERSION = 1
CHUNK = 1 << 20
SUFFIX = ".eve-brain"
PASSWORD_MIN = 12
PASSWORD_MAX = 1024
#: scrypt cost written into new files.
SCRYPT_N, SCRYPT_R, SCRYPT_P = 1 << 17, 8, 1
#: Highest cost a file may ask for: the cost Eve writes. The header is read before anything is
#: authenticated, so a forged one must not make Eve spend more memory (128 MiB) or time.
_MAX_N, _MAX_R, _MAX_P = SCRYPT_N, SCRYPT_R, SCRYPT_P
#: One key derivation at a time (each takes 128 MiB): imports and exports wait in turn.
_KDF = threading.Lock()
_MAX_HEADER = 4096
_LEN = struct.Struct(">I")


class SealedError(EveError):
    """The file cannot be opened with this password, or it is damaged."""

    status_code = 400
    code = "wrong_password"


class WeakPasswordError(EveError):
    """The export password is too short or too long."""

    status_code = 422
    code = "weak_password"


def check_password(password: str) -> None:
    """At least 12 characters (ISO 27001 A.5.17 guidance for a file that may travel)."""
    if not (PASSWORD_MIN <= len(password) <= PASSWORD_MAX):
        raise WeakPasswordError(
            f"the export password needs {PASSWORD_MIN} to {PASSWORD_MAX} characters",
            min=PASSWORD_MIN,
        )


def is_sealed(path: Path) -> bool:
    """Whether ``path`` starts like a sealed Brain file."""
    with path.open("rb") as handle:
        return handle.read(len(MAGIC)) == MAGIC


def _key(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    with _KDF:
        return Scrypt(salt=salt, length=32, n=n, r=r, p=p).derive(password.encode("utf-8"))


def _nonce(prefix: bytes, index: int, last: bool) -> bytes:
    return prefix + index.to_bytes(4, "big") + (b"\x01" if last else b"\x00")


def seal(source: Path, target: Path, password: str) -> None:
    """Write ``source`` sealed with ``password`` to ``target`` (mode 600)."""
    check_password(password)
    salt = os.urandom(16)
    prefix = os.urandom(7)
    header = json.dumps(
        {
            "kdf": "scrypt",
            "n": SCRYPT_N,
            "r": SCRYPT_R,
            "p": SCRYPT_P,
            "salt": base64.b64encode(salt).decode(),
            "nonce": base64.b64encode(prefix).decode(),
            "chunk": CHUNK,
        },
        separators=(",", ":"),
    ).encode()
    aead = AESGCM(_key(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P))
    preamble = MAGIC + bytes([VERSION]) + _LEN.pack(len(header)) + header
    fd = hostos.open_fd(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as out, source.open("rb") as src:
        out.write(preamble)
        index = 0
        block = src.read(CHUNK)
        while True:
            following = src.read(CHUNK)
            last = not following
            sealed = aead.encrypt(_nonce(prefix, index, last), block, preamble)
            out.write(_LEN.pack(len(sealed)))
            out.write(sealed)
            if last:
                break
            block, index = following, index + 1
        out.flush()
        os.fsync(out.fileno())


def _read_exact(handle: BinaryIO, size: int) -> bytes:
    data = handle.read(size)
    if len(data) != size:
        raise SealedError("the file is cut off or damaged")
    return data


def unseal(source: Path, target: Path, password: str, *, max_bytes: int) -> int:
    """Open ``source`` with ``password`` into ``target``. Returns the plain size.

    Stops with :class:`SealedError` as soon as a chunk does not authenticate, and when the
    plain size would pass ``max_bytes``. A partly written ``target`` is deleted.
    """
    try:
        with source.open("rb") as src:
            if src.read(len(MAGIC)) != MAGIC or _read_exact(src, 1)[0] != VERSION:
                raise SealedError("not a sealed Eve Brain file")
            (size,) = _LEN.unpack(_read_exact(src, 4))
            if size > _MAX_HEADER:
                raise SealedError("damaged header")
            header_bytes = _read_exact(src, size)
            preamble = MAGIC + bytes([VERSION]) + _LEN.pack(size) + header_bytes
            try:
                header = json.loads(header_bytes)
                n, r, p = int(header["n"]), int(header["r"]), int(header["p"])
                salt = base64.b64decode(header["salt"], validate=True)
                prefix = base64.b64decode(header["nonce"], validate=True)
                chunk = int(header["chunk"])
            except (ValueError, KeyError, TypeError) as exc:
                raise SealedError("damaged header") from exc
            if (
                header.get("kdf") != "scrypt"
                or not (2 <= n <= _MAX_N and n & (n - 1) == 0)
                or not (1 <= r <= _MAX_R and 1 <= p <= _MAX_P)
                or len(salt) < 16
                or len(prefix) != 7
                or not (1 <= chunk <= 16 * CHUNK)
            ):
                raise SealedError("damaged header")
            aead = AESGCM(_key(password, salt, n, r, p))
            written = 0
            fd = hostos.open_fd(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as out:
                index = 0
                while True:
                    raw = src.read(4)
                    if len(raw) != 4:
                        raise SealedError("the file is cut off")  # no record marked last
                    (length,) = _LEN.unpack(raw)
                    if length > chunk + 16:
                        raise SealedError("damaged record")
                    record = _read_exact(src, length)
                    plain = None
                    for last in (False, True):
                        try:
                            plain = aead.decrypt(_nonce(prefix, index, last), record, preamble)
                        except InvalidTag:
                            continue
                        break
                    if plain is None:
                        raise SealedError("wrong password or damaged file")
                    written += len(plain)
                    if written > max_bytes:
                        raise SealedError("the file is larger than allowed")
                    out.write(plain)
                    if last:
                        if src.read(1):
                            raise SealedError("data after the end of the file")
                        break
                    index += 1
            return written
    except (SealedError, OSError):
        target.unlink(missing_ok=True)
        raise
