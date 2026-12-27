# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
from __future__ import annotations

import pytest

from eve.core.config import Settings
from eve.core.errors import NotFoundError
from eve.security.columns import CORE_ENCRYPTED, reencrypt
from eve.security.secrets import InvalidSecretError, SecretStore
from eve.security.vault import Vault, add_rotation_key, drop_old_keys
from eve.state import AppState


def test_set_get_list_delete(state: AppState) -> None:
    store = state.secrets
    store.set("telegram.bot_token", "123:abc", description="bot", actor="trung")
    store.set("telegram.bot_token", "123:def", actor="trung")
    assert store.get("telegram.bot_token") == "123:def"
    assert store.names() == ["telegram.bot_token"]
    store.delete("telegram.bot_token", actor="trung")
    with pytest.raises(NotFoundError):
        store.get("telegram.bot_token")
    with pytest.raises(NotFoundError):
        store.delete("telegram.bot_token")
    actions = [e.action for e in state.audit.recent()]
    assert actions[:3] == ["secret.delete", "secret.set", "secret.set"]


def test_value_is_encrypted_at_rest(state: AppState) -> None:
    state.secrets.set("anthropic.api_key", "sk-plaintext-value")
    with state.db.engine.connect() as conn:
        raw = conn.exec_driver_sql("select ciphertext from secrets").scalar()
    assert raw
    assert "plaintext" not in raw


@pytest.mark.parametrize(("name", "value"), [("Bad Name", "x"), ("ok", ""), ("ok", "x" * 70000)])
def test_rejects_invalid(state: AppState, name: str, value: str) -> None:
    with pytest.raises(InvalidSecretError):
        state.secrets.set(name, value)


def test_reencrypt_after_rotation(state: AppState, settings: Settings) -> None:
    core = state.core
    core.secrets.set("a", "1")
    key = settings.resolved_master_key_file
    add_rotation_key(key)
    assert (
        reencrypt(core.db, CORE_ENCRYPTED, Vault.from_file(key).rotate)["secrets.ciphertext"] == 1
    )
    drop_old_keys(key)
    final = SecretStore(core.db, Vault.from_file(key), core.audit)
    assert final.get("a") == "1"
