# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""How the learning loop writes, what it learns, and what each run did (v0.0.3 Đợt 5, H20).

* ``learning_settings``: ``mode`` (``auto`` writes, ``suggest`` sends everything to "Chờ
  duyệt", ``dry_run`` writes nothing), ``kinds`` (switches per kind of thing learned),
  ``min_turns`` (owner messages a chat needs before a batch, moved by the yield rule) and
  ``yields`` (1/0 for the last automatic batches).
* ``learning_runs``: ``trigger`` (``auto`` or ``manual``), ``tokens`` used and ``details``
  (what was refused, proposed or only tried), for the daily log and the figures.
* ``learned_memories.run_id``: the run that wrote a memory ("Hoàn tác lần học gần nhất").

Downgrade drops them all.

Revision ID: 0031_learning_modes
Revises: 0030_team_judge
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031_learning_modes"
down_revision: str | None = "0030_team_judge"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("learning_settings") as batch:
        batch.add_column(sa.Column("mode", sa.String(length=10), nullable=True))
        batch.add_column(sa.Column("kinds", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("min_turns", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("yields", sa.JSON(), nullable=True))
    with op.batch_alter_table("learning_runs") as batch:
        batch.add_column(
            sa.Column("trigger", sa.String(length=10), nullable=False, server_default="auto")
        )
        batch.add_column(sa.Column("tokens", sa.Integer(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("details", sa.JSON(), nullable=True))
    with op.batch_alter_table("learned_memories") as batch:
        batch.add_column(sa.Column("run_id", sa.Integer(), nullable=True))
    op.create_index("ix_learned_memories_run_id", "learned_memories", ["run_id"])


def downgrade() -> None:
    op.drop_index("ix_learned_memories_run_id", table_name="learned_memories")
    with op.batch_alter_table("learned_memories") as batch:
        batch.drop_column("run_id")
    with op.batch_alter_table("learning_runs") as batch:
        batch.drop_column("details")
        batch.drop_column("tokens")
        batch.drop_column("trigger")
    with op.batch_alter_table("learning_settings") as batch:
        batch.drop_column("yields")
        batch.drop_column("min_turns")
        batch.drop_column("kinds")
        batch.drop_column("mode")
