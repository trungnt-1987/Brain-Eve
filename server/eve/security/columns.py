# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Every database column that holds a Fernet token, in one list (ADR 0012).

Key rotation (``eve keys rotate``) and the move to per-Brain keys (the split of eve.db) both
walk this list, so a column cannot be forgotten by one of them. A new encrypted column must be
added here; ``tests/test_brains_split.py`` fails when a model has one that is not listed.

ISO/IEC 27001:2022 A.8.24: no ciphertext stays under a retired key.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import sqlalchemy as sa

from eve.core.db import Database


@dataclass(frozen=True)
class EncryptedColumn:
    """``table.column`` holds a Fernet token; ``key`` is the table's primary key column."""

    table: str
    key: str
    column: str


#: Encrypted with the master key, in the core database.
CORE_ENCRYPTED: tuple[EncryptedColumn, ...] = (
    EncryptedColumn("secrets", "name", "ciphertext"),
    EncryptedColumn("users", "id", "totp_secret_enc"),
)
#: Encrypted with the Brain's own key, in each ``brain.db``.
BRAIN_ENCRYPTED: tuple[EncryptedColumn, ...] = (
    EncryptedColumn("secrets", "name", "ciphertext"),
    EncryptedColumn("mcp_servers", "id", "config"),
    EncryptedColumn("tool_results", "id", "ciphertext"),
    EncryptedColumn("approvals", "id", "arguments_enc"),
    EncryptedColumn("chatbot_messages", "id", "text_enc"),
    EncryptedColumn("chatbot_customers", "id", "profile_enc"),
    EncryptedColumn("chatbot_events", "id", "text_enc"),
    EncryptedColumn("chatbot_chats", "id", "note_enc"),
    EncryptedColumn("chatbot_chats", "id", "draft_enc"),
    EncryptedColumn("chatbot_chats", "id", "last_preview_enc"),
    EncryptedColumn("chatbot_avatars", "id", "data_enc"),
    EncryptedColumn("chatbot_member_avatars", "id", "data_enc"),
    EncryptedColumn("chatbot_agent_notes", "id", "text_enc"),
    # Cải tiến có kiểm chứng (5H): test cases and trial answers. Its version files
    # (<brain data>/improvement/*.enc) are rotated by Blobs.rotate.
    EncryptedColumn("improvement_cases", "id", "input_enc"),
    EncryptedColumn("improvement_cases", "id", "contract_enc"),
    EncryptedColumn("improvement_trials", "id", "output_enc"),
    EncryptedColumn("improvement_experiments", "id", "failure"),
    # The text of a file as it was before Eve changed it in a pinned working folder (v0.1.0).
    EncryptedColumn("work_changes", "id", "before"),
    # Meetings (v0.1.30): the key of each meeting's sound files, the members' addresses.
    EncryptedColumn("meetings", "id", "audio_key_enc"),
    EncryptedColumn("meeting_members", "id", "contact_enc"),
)


def reencrypt(
    db: Database, columns: tuple[EncryptedColumn, ...], transform: Callable[[str], str]
) -> dict[str, int]:
    """Replace every token in ``columns`` with ``transform(token)``, in one transaction.

    Returns the number of values changed per ``table.column``. Empty values are left alone.
    Any error rolls the whole transaction back, so the database never holds a mix of keys.
    """
    counts: dict[str, int] = {}
    with db.session() as session:
        for spec in columns:
            table = sa.table(spec.table, sa.column(spec.key), sa.column(spec.column))
            key, value = table.c[spec.key], table.c[spec.column]
            rows = session.execute(sa.select(key, value).where(value.is_not(None))).all()
            done = 0
            for row_key, token in rows:
                if not token:
                    continue
                session.execute(
                    sa.update(table).where(key == row_key).values({spec.column: transform(token)})
                )
                done += 1
            counts[f"{spec.table}.{spec.column}"] = done
    return counts
