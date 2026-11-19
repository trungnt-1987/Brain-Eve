# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
from __future__ import annotations

import os
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from eve.core.errors import ConfigurationError
from eve.security import vault as vault_mod
from eve.security.vault import Vault, VaultError


def test_init_creates_private_file(tmp_path: Path) -> None:
    key = tmp_path / "keys" / "master.key"
    vault_mod.init_master_key(key)
    if os.name == "posix":
        assert oct(key.stat().st_mode & 0o777) == "0o600"
        assert oct(key.parent.stat().st_mode & 0o777) == "0o700"
    with pytest.raises(ConfigurationError, match="already exists"):
        vault_mod.init_master_key(key)


def test_round_trip(vault: Vault) -> None:
    token = vault.encrypt("xin chào")
    assert "xin" not in token
    assert vault.decrypt(token) == "xin chào"


def test_wrong_key_fails(vault: Vault) -> None:
    other = Vault([Fernet.generate_key()])
    with pytest.raises(VaultError):
        other.decrypt(vault.encrypt("x"))
    with pytest.raises(VaultError):
        other.rotate(vault.encrypt("x"))
    with pytest.raises(VaultError):
        vault.decrypt("not-a-token")


def test_rotation_keeps_old_data(tmp_path: Path) -> None:
    key = tmp_path / "master.key"
    vault_mod.init_master_key(key)
    old = Vault.from_file(key).encrypt("secret")
    assert vault_mod.add_rotation_key(key) == 2
    rotated_vault = Vault.from_file(key)
    new = rotated_vault.rotate(old)
    vault_mod.drop_old_keys(key)
    final = Vault.from_file(key)
    assert final.decrypt(new) == "secret"
    with pytest.raises(VaultError):
        final.decrypt(old)


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
def test_refuses_world_readable(tmp_path: Path) -> None:
    key = tmp_path / "master.key"
    vault_mod.init_master_key(key)
    key.chmod(0o644)
    with pytest.raises(ConfigurationError, match="chmod 600"):
        Vault.from_file(key)


@pytest.mark.parametrize("content", [b"", b"\n", b"not-a-key\n"])
def test_rejects_bad_files(tmp_path: Path, content: bytes) -> None:
    key = tmp_path / "master.key"
    key.write_bytes(content)
    key.chmod(0o600)
    with pytest.raises(ConfigurationError):
        Vault.from_file(key)


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="eve keys init"):
        Vault.from_file(tmp_path / "nope")
    with pytest.raises(ConfigurationError):
        Vault([])


def test_live_vault_follows_rotation(tmp_path: Path) -> None:
    """A running server keeps working while ``eve keys rotate`` runs beside it."""
    key = tmp_path / "master.key"
    vault_mod.init_master_key(key)
    server = Vault.from_file(key)
    stored = server.encrypt("telegram-token")
    vault_mod.add_rotation_key(key)
    stored = Vault.from_file(key).rotate(stored)  # what the CLI writes back
    written_during = server.encrypt("written-during-rotation")
    vault_mod.drop_old_keys(key)
    assert server.decrypt(stored) == "telegram-token"
    assert Vault.from_file(key).decrypt(written_during) == "written-during-rotation"


def test_live_vault_keeps_keys_if_file_breaks(tmp_path: Path) -> None:
    key = tmp_path / "master.key"
    vault_mod.init_master_key(key)
    server = Vault.from_file(key)
    token = server.encrypt("x")
    key.write_bytes(b"garbage\n")
    assert server.decrypt(token) == "x"
    key.unlink()
    assert server.decrypt(token) == "x"
