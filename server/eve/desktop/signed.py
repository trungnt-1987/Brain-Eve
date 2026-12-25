# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Reads what the owner of Eve signed for Windows (ADR 0029, point 9).

The installer carries no certificate of Windows' own kind, so Windows cannot say who made it.
Eve therefore trusts one thing only: an annotated git tag ``windows-vX.Y.Z``, signed with the
release key that also signs ``eve-vX.Y.Z``. Its message says which file belongs to the version,
how large it is and its SHA-256. Somebody who takes over the GitHub account can replace files,
but cannot make such a tag. The public half of the key is below, the private half never leaves
the owner's computer.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
import struct
from datetime import date
from typing import Any, Literal

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from eve.system.updates import VERSION_PATTERN

#: The same key as RELEASE_SIGNER in deploy/eve-cai-dat.sh. A new key is added here in a version
#: signed with the old one, which goes away in the version after.
KEYS: tuple[str, ...] = ("AAAAC3NzaC1lZDI1NTE5AAAAIJl5Emfe68zHjynXuoQwP5e7f45r0ZO4eVchcKL4kmL8",)

#: Largest signed file that is read at all.
MAX_BYTES = 512_000
MAX_SETUP_BYTES = 2_000_000_000
BEGIN, END = "-----BEGIN SSH SIGNATURE-----", "-----END SSH SIGNATURE-----"
_HEAD = re.compile(
    r"object (?P<commit>[0-9a-f]{40})\ntype commit\ntag windows-v(?P<version>[0-9.]{5,14})\n"
    r"tagger [^\n]{1,300}\n\n"
)


class NotSignedError(Exception):
    """This file does not come from the owner of Eve, or it is damaged."""


class Notes(BaseModel):
    """What a version brings. The sections are read with the same care as on a server."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    version: str = Field(pattern=VERSION_PATTERN)
    released_on: date | None = Field(default=None, alias="date")
    sections: list[dict[str, Any]] = Field(default_factory=list, max_length=12)


class Setup(BaseModel):
    """The newest version for Windows, as signed."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    schema_version: Literal[1] = Field(alias="schema")
    version: str = Field(pattern=VERSION_PATTERN)
    size: int = Field(gt=0, le=MAX_SETUP_BYTES)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    #: Room the program takes once installed.
    installed: int = Field(gt=0, le=20_000_000_000)
    #: Newest first; the first one is this version.
    releases: list[Notes] = Field(min_length=1, max_length=10)
    commit: str = ""


def _take(data: bytes) -> tuple[bytes, bytes]:
    """One length-prefixed string of the SSH format, and the rest."""
    (size,) = struct.unpack_from(">I", data)
    if size > len(data) - 4:
        raise NotSignedError("the signature is cut short")
    return data[4 : 4 + size], data[4 + size :]


def _string(data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + data


def check(message: bytes, armored: str, keys: tuple[str, ...]) -> None:
    """Raise unless ``armored`` is an Ed25519 signature that git made over ``message`` with one
    of ``keys`` (the format is OpenSSH's PROTOCOL.sshsig)."""
    try:
        blob = base64.b64decode("".join(armored.split()), validate=True)
        if blob[:10] != b"SSHSIG" + struct.pack(">I", 1):
            raise NotSignedError("not an SSH signature")
        public, rest = _take(blob[10:])
        namespace, rest = _take(rest)
        reserved, rest = _take(rest)
        algorithm, rest = _take(rest)
        signature, rest = _take(rest)
        kind, raw = _take(signature)
        raw, more = _take(raw)
        name, point = _take(public)
        point, tail = _take(point)
    except (binascii.Error, struct.error, ValueError) as exc:
        raise NotSignedError("not an SSH signature") from exc
    if rest or more or tail or name != b"ssh-ed25519" or kind != name or namespace != b"git":
        raise NotSignedError("a signature of another kind")
    if public not in [base64.b64decode(key) for key in keys]:
        raise NotSignedError("signed with a key Eve does not know")
    if algorithm not in (b"sha512", b"sha256"):
        raise NotSignedError("a signature of another kind")
    digest = hashlib.new(algorithm.decode(), message).digest()
    parts = (namespace, reserved, algorithm, digest)
    try:
        Ed25519PublicKey.from_public_bytes(point).verify(
            raw, b"SSHSIG" + b"".join(_string(part) for part in parts)
        )
    except (InvalidSignature, ValueError) as exc:
        raise NotSignedError("the signature does not fit the text") from exc


def read(raw: bytes, keys: tuple[str, ...] = KEYS) -> Setup:
    """The signed tag as ``git cat-file tag`` prints it. Nothing of it is believed before the
    signature was checked."""
    if len(raw) > MAX_BYTES:
        raise NotSignedError("too large")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise NotSignedError("not text") from exc
    signed, begin, rest = text.partition(BEGIN)
    armored, end, after = rest.partition(END)
    if not begin or not end or after.strip():
        raise NotSignedError("there is no signature")
    check(signed.encode("utf-8"), armored, keys)
    head = _HEAD.match(signed)
    if head is None:
        raise NotSignedError("a tag of another kind")
    try:
        setup = Setup.model_validate_json(signed[head.end() :])
    except ValidationError as exc:
        raise NotSignedError("the tag does not describe a setup file") from exc
    if not setup.version == head["version"] == setup.releases[0].version:
        raise NotSignedError("the tag names another version")
    return setup.model_copy(update={"commit": head["commit"]})
