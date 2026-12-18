# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The customer's name the owner sets in the Hội thoại (v0.1.16, item 7).

Two names live in a customer's profile:

* ``name``: the one the channel reports (Zalo's display name, the Facebook name, ...), filled
  by itself and never touched by the owner;
* ``name_owner``: the one the owner gave, in Eve or (personal Zalo) as the friend's alias
  ("tên gợi nhớ"). It wins over the channel's name; clearing it brings that name back.

For a personal Zalo 1:1 chat the owner's name and the alias are kept in step both ways. Eve
pushes a change at once; Zalo's alias list is read every 15 minutes (and when a conversation is
opened). Conflicts: the last write wins. Zalo's list carries one ``updateTime`` (its newest
change): when the person's alias differs from the one Eve saw last, Zalo wins if that time is
after Eve's own save. Without a usable time, an edit made in Eve in the last 15 minutes wins.

``name_sync`` tells the page where the name stands:

* ``zalo``: the same name is the alias on Zalo;
* ``local``: kept in Eve only (an OA, Facebook or other channel, a group, a person who is not
  the account's friend, or Zalo refused); ``name_sync_reason`` says which;
* ``pending``: not on Zalo yet (the account was not logged in, the sidecar was busy); the next
  round tries again, at most ``MAX_TRIES`` times;
* ``failed``: those tries ran out. It is tried once more after six hours, at most twice.

While a name is ``pending`` (Eve's edit has not reached Zalo yet), an alias read from Zalo
never replaces it: Zalo's ``updateTime`` is the newest change of the whole list, so it may be
newer than Eve's edit even when this person's alias is older (QA S5).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from eve.channels.zalo_personal import clean_text_line

NAME_MAX = 60
SYNC_STATES = ("zalo", "local", "pending", "failed")
#: Without Zalo's change time, an edit made in Eve this recently is kept over Zalo's alias.
OWN_EDIT_WINS_MS = 15 * 60_000
MAX_TRIES = 3
#: A ``failed`` name is tried once more this long after it failed (QA S2: an account that was
#: logged out for hours gets its names out when it is back), at most ``FAILED_REVIVALS`` times.
FAILED_RETRY_MS = 6 * 3600_000
FAILED_REVIVALS = 2


def clean_name(value: object) -> str:
    """A name as Eve keeps it (see :func:`clean_text_line`); the caller checks the length."""
    return clean_text_line(value)


#: A time outside 2000..2100 is not a real change time (v0.1.17): Zalo does not document the
#: unit of ``updateTime``, and one bad value stored once made every Hội thoại list fail.
_STAMP_MIN_MS = 946_684_800_000
_STAMP_MAX_MS = 4_102_444_800_000


def stamp_ms(value: object) -> int | None:
    """Zalo's ``updateTime`` (or a stored time) as epoch ms; seconds become ms, micro- and
    nanoseconds too; a value that still lies outside 2000..2100 (or is no number) is None."""
    if isinstance(value, bool):
        return None
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError, OverflowError):
        return None
    if number != number or number <= 0 or number == float("inf"):  # NaN, nothing, infinite
        return None
    if number < 1e11:
        number *= 1000  # seconds
    for _ in range(2):  # microseconds, then nanoseconds; nothing smaller is a real unit
        if number > _STAMP_MAX_MS:
            number /= 1000
    ms = int(number)
    return ms if _STAMP_MIN_MS <= ms <= _STAMP_MAX_MS else None


def effective_name(profile: dict[str, Any], title: str = "") -> str:
    """The name to show and to give the bot: the owner's, else the channel's, else the title."""
    return (
        str(profile.get("name_owner") or "").strip()
        or str(profile.get("name") or "").strip()
        or title
    )


def name_view(profile: dict[str, Any], title: str = "") -> dict[str, Any]:
    """What the page needs about the name (see the module notes)."""
    owner = str(profile.get("name_owner") or "")
    sync = str(profile.get("name_sync") or "")
    saved = stamp_ms(profile.get("name_owner_at"))
    return {
        "name": effective_name(profile, title),
        "name_owner": owner,
        "name_platform": str(profile.get("name") or "") or title,
        "name_sync": sync if sync in SYNC_STATES else "local",
        "name_sync_reason": str(profile.get("name_sync_reason") or ""),
        "name_saved_at": (
            datetime.fromtimestamp(saved / 1000, UTC).isoformat() if saved is not None else None
        ),
    }


def profile_out(profile: dict[str, Any], title: str = "") -> dict[str, Any]:
    """A profile as the page gets it: ``name`` is the effective name, the bookkeeping hidden."""
    out = {k: v for k, v in profile.items() if not k.startswith("_") and k not in _HIDDEN}
    out.update(name_view(profile, title))
    return out


_HIDDEN = frozenset(
    {
        "name_owner_at",
        "name_alias_seen",
        "name_sync_tries",
        "name_sync_failed_at",
        "name_sync_revived",
    }
)


def zalo_alias_change(
    profile: dict[str, Any], alias: str, update_ms: int | None, now_ms: int
) -> dict[str, Any] | None:
    """What to save when Zalo's alias for this person is ``alias`` ("" none); None: nothing.

    Only a change since the alias Eve saw last counts (a person never renamed on Zalo keeps
    the name set in Eve). Last write wins, as the module notes say."""
    alias = clean_name(alias)[:NAME_MAX]
    update_ms = stamp_ms(update_ms) if update_ms is not None else None  # v0.1.17: sane or None
    seen = str(profile.get("name_alias_seen") or "")
    if alias == seen:
        return None
    owner = str(profile.get("name_owner") or "")
    if alias == owner:
        return {"name_alias_seen": alias, "name_sync": "zalo", "name_sync_reason": "",
                "name_sync_tries": 0}  # fmt: skip
    owner_at = stamp_ms(profile.get("name_owner_at"))
    if owner_at is None:
        zalo_wins = True
    elif profile.get("name_sync") == "pending":
        zalo_wins = False  # Eve's edit is still on its way to Zalo: it wins (QA S5)
    elif update_ms is not None:
        zalo_wins = update_ms > owner_at
    else:
        zalo_wins = now_ms - owner_at > OWN_EDIT_WINS_MS
    if not zalo_wins:
        # Eve's edit is newer: it goes to Zalo on the next round.
        return {"name_alias_seen": alias, "name_sync": "pending",
                "name_sync_reason": "newer_in_eve", "name_sync_tries": 0}  # fmt: skip
    return {
        "name_owner": alias,
        "name_owner_at": update_ms or now_ms,
        "name_alias_seen": alias,
        "name_sync": "zalo",
        "name_sync_reason": "",
        "name_sync_tries": 0,
    }
