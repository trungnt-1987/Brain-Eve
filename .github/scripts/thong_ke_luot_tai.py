# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Keep the repository's clone and view counts past GitHub's 14-day window (ADR 0017, C9).

Reads /traffic/clones and /traffic/views (per day) with the token in EVE_TRAFFIC_TOKEN and merges
them into a CSV file: one row per UTC day, with the totals GitHub reports. The last days GitHub
returns may still grow, so a day already in the file takes the larger number. No names, no IPs:
GitHub only gives totals.

Usage: python3 -I thong_ke_luot_tai.py <owner/repo> <csv path>
"""

from __future__ import annotations

import csv
import json
import os
import sys
import urllib.request
from pathlib import Path

FIELDS = ("ngay", "clone", "may_clone", "luot_xem", "nguoi_xem")
API = "https://api.github.com/repos/{repo}/traffic/{kind}?per=day"


def fetch(repo: str, kind: str, token: str) -> dict[str, tuple[int, int]]:
    req = urllib.request.Request(  # noqa: S310 - fixed https URL
        API.format(repo=repo, kind=kind),
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "eve-thong-ke",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310  # nosec B310
        doc = json.load(resp)
    return {row["timestamp"][:10]: (int(row["count"]), int(row["uniques"])) for row in doc[kind]}


def main() -> int:
    repo, out = sys.argv[1], Path(sys.argv[2])
    token = os.environ.get("EVE_TRAFFIC_TOKEN", "")
    if not token:
        print("::notice::Chưa có secret EVE_TRAFFIC_TOKEN: bỏ qua lần lưu số liệu này.")
        return 0
    clones = fetch(repo, "clones", token)
    views = fetch(repo, "views", token)
    rows: dict[str, dict[str, int]] = {}
    if out.exists():
        with out.open(newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                rows[r["ngay"]] = {k: int(r[k]) for k in FIELDS[1:]}
    for day in sorted(set(clones) | set(views)):
        c, cu = clones.get(day, (0, 0))
        v, vu = views.get(day, (0, 0))
        new = {"clone": c, "may_clone": cu, "luot_xem": v, "nguoi_xem": vu}
        old = rows.get(day, {})
        rows[day] = {k: max(new[k], old.get(k, 0)) for k in new}
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(FIELDS)
        for day in sorted(rows):
            w.writerow([day, *(rows[day][k] for k in FIELDS[1:])])
    total = sum(r["clone"] for r in rows.values())
    print(f"{len(rows)} ngày, tổng {total} lượt clone")
    return 0


if __name__ == "__main__":
    sys.exit(main())
