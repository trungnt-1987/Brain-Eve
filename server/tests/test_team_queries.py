# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""What Eve asks all the time has an index (DEV3-06, DEV2-01): these tables only grow."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from eve.state import AppState


@pytest.mark.parametrize(
    ("sql", "index"),
    [
        (
            "SELECT team_id FROM team_turns WHERE status = 'queued' AND job_id IS NULL",
            "ix_team_turns_status",
        ),
        ("SELECT id FROM team_jobs WHERE status = 'queued'", "ix_team_jobs_status"),
        (
            "SELECT id FROM team_jobs WHERE status = 'blocked' AND blocked = 'x'",
            "ix_team_jobs_status",
        ),
        (
            "SELECT id FROM chatbot_messages WHERE account_id = 'a' AND chat_id = 'c'"
            " AND msg_id = 'm'",
            "ix_chatbot_messages_msg",
        ),
    ],
)
def test_frequent_questions_use_an_index(state: AppState, sql: str, index: str) -> None:
    with state.db.session() as session:
        plan = " ".join(str(row[3]) for row in session.execute(text(f"EXPLAIN QUERY PLAN {sql}")))
    assert index in plan, plan
