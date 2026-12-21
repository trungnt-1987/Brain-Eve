# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Build the Eve Store catalog (``index.json`` + ``packs/*.zip``) from a checkout of the
sample store's packs.

    python scripts/store/build_catalog.py --source <sample-store-checkout> --out <folder>

Only the packs listed in ``selection.json`` are built. The text of every assistant and skill
is copied word for word from the sample pack (which copies the original MIT or Apache-2.0
work); the licence text of the original author is kept in the pack (``LICENSE.txt``) and the
source is named in ``NOTICE.md``. Non-text files (fonts, images, PDF) are left out: Eve keeps
text only. Run it from ``server/`` with Eve installed (it uses Eve's own pack reader to check
every pack it writes).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from eve.brain.notes import render_note, split_frontmatter
from eve.skills.store import IMPORT_MAX_FILES, IMPORT_SUFFIXES, SCRIPT_SUFFIXES
from eve.store.pack import MAX_FILE_BYTES, SLUG, read_pack

MAX_SKILL_BYTES = 2_000_000
STAMP = (2026, 12, 21, 0, 0, 0)
UPDATED = "2026-12-21"


def slugify(value: str) -> str:
    out = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return out[:60].strip("-")


def plain(text: Any) -> Any:
    """Vietnamese text without a comma before "và" (the project's spelling rule)."""
    if isinstance(text, dict):
        return {k: plain(v) for k, v in text.items()}
    return re.sub(r",\s+và\b", " và", text) if isinstance(text, str) else text


def zip_bytes(files: dict[str, str]) -> bytes:
    """A reproducible zip: sorted names, fixed time, no extra fields."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, files[name].encode("utf-8"))
    return buffer.getvalue()


def license_text(pack: Path) -> str:
    docs = pack / "docs"
    for name in ("LICENSE-goc.txt", "LICENSE.txt", "LICENSE-goc.md", "LICENSE"):
        if (docs / name).is_file():
            return (docs / name).read_text(encoding="utf-8")
    for path in sorted(docs.glob("LICENSE*")):
        return path.read_text(encoding="utf-8")
    # A pack that only carries the licence file of each skill: join the different ones.
    texts: list[str] = []
    for path in sorted(pack.glob("skills/*/LICENSE*")):
        text = path.read_text(encoding="utf-8").strip()
        if text and text not in texts:
            texts.append(text)
    return "\n\n-----\n\n".join(texts)


def agents_of(pack: Path, category: str, files: dict[str, str]) -> list[dict[str, str]]:
    found = []
    for path in sorted((pack / "agents").glob("*.md")):
        if path.is_symlink():
            continue
        front, body = split_frontmatter(path.read_text(encoding="utf-8"))
        slug = slugify(str(front.get("slug") or path.stem))
        name = str(front.get("name") or "").strip()
        if not SLUG.match(slug) or not name or not body.strip():
            raise SystemExit(f"{pack.name}: agent {path.name} is incomplete")
        tags = [str(t) for t in (front.get("tags") or [])][:6]
        header: dict[str, Any] = {"name": name, "role": str(front.get("role") or "")}
        header["tags"] = tags or [category]
        if front.get("skills"):
            header["skills"] = [str(s) for s in front["skills"]]
        files[f"agents/{slug}.md"] = render_note(header, body.strip() + "\n")
        found.append({"slug": slug, "name": name})
    return found


def skills_of(pack: Path, category: str, files: dict[str, str]) -> tuple[list[dict[str, Any]], int]:
    found: list[dict[str, Any]] = []
    skipped = 0
    for folder in sorted(p for p in (pack / "skills").iterdir() if p.is_dir()):
        skill_md = folder / "SKILL.md"
        if folder.is_symlink() or skill_md.is_symlink() or not skill_md.is_file():
            continue
        front, body = split_frontmatter(skill_md.read_text(encoding="utf-8"))
        slug = slugify(folder.name)
        desc = re.sub(r"\s+", " ", str(front.get("description") or "")).strip()
        if not SLUG.match(slug) or not desc:
            print(f"SKIPPED skill {pack.name}/{folder.name}: no description", file=sys.stderr)
            skipped += 1
            continue
        header = {
            "name": str(front.get("name") or folder.name).strip()[:80],
            "description": desc[:1024],
            "group": category,
        }
        out = {f"skills/{slug}/SKILL.md": render_note(header, body.strip() + "\n")}
        scripts = 0
        total = 0
        for path in sorted(p for p in folder.rglob("*") if p.is_file() and not p.is_symlink()):
            rel = path.relative_to(folder).as_posix()
            parts = PurePosixPath(rel).parts
            if rel == "SKILL.md":
                continue
            if (
                any(p.startswith(".") or p in ("node_modules", "__pycache__") for p in parts)
                or not rel.lower().endswith(IMPORT_SUFFIXES)
                or path.stat().st_size > MAX_FILE_BYTES
                or len(out) > IMPORT_MAX_FILES
                or total + path.stat().st_size > MAX_SKILL_BYTES
            ):
                skipped += 1
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                skipped += 1
                continue
            total += len(text)
            scripts += rel.lower().endswith(SCRIPT_SUFFIXES)
            out[f"skills/{slug}/{rel}"] = text
        files.update(out)
        found.append({"slug": slug, "name": header["name"], "scripts": scripts})
    return found, skipped


def build(source: Path, out: Path, selection: list[dict[str, Any]]) -> dict[str, Any]:
    packs_dir = out / "packs"
    packs_dir.mkdir(parents=True, exist_ok=True)
    items = []
    for row in selection:
        folder = source / "packs" / row["pack"]
        meta = yaml.safe_load((folder / "javis-pack.yaml").read_text(encoding="utf-8"))
        pid = str(meta["id"]).removeprefix("javis.")
        kind = "agent" if (meta.get("provides") or {}).get("agents") else "skill"
        author = meta.get("author") or {}
        lic = str(meta.get("license") or "")
        text = license_text(folder)
        if not lic or not text.strip():
            # No licence text of the original author: the pack is not built (the copyright
            # notice an MIT or Apache licence asks to keep is missing).
            print(f"SKIPPED {row['pack']}: no licence text", file=sys.stderr)
            continue
        files: dict[str, str] = {}
        skipped = 0
        if kind == "agent":
            made = agents_of(folder, row["category"], files)
            count = len(made)
        else:
            made, skipped = skills_of(folder, row["category"], files)
            count = len(made)
        if not made:
            print(f"SKIPPED {row['pack']}: nothing usable inside", file=sys.stderr)
            continue
        tier = "code" if any(s.get("scripts") for s in made if kind == "skill") else "data"
        version = str(meta.get("version") or "1.0.0")
        homepage = str(meta.get("homepage") or author.get("url") or "")
        files["LICENSE.txt"] = text if text.endswith("\n") else text + "\n"
        files["NOTICE.md"] = (
            f"# {pid}\n\nText copied from the work of {author.get('name', '?')} "
            f"({author.get('url', '')}), licence {lic}.\nThe licence text of the original "
            f"author is in LICENSE.txt and must stay with this pack.\n"
            f"Source: {homepage}\n"
            "The Vietnamese names and short descriptions come from the sample store the pack "
            "was taken from.\n"
        )
        files["eve-pack.json"] = json.dumps(
            {
                "format": "eve-pack",
                "spec": 1,
                "id": pid,
                "version": version,
                "kind": kind,
                "tier": tier,
                "license": lic,
                "author": {"name": author.get("name", ""), "url": author.get("url", "")},
            },
            ensure_ascii=False,
            indent=1,
        )
        data = zip_bytes(files)
        pack = read_pack(data)  # Eve's own reader must accept what is written
        if pack.id != pid or pack.tier != tier:
            raise SystemExit(f"{pid}: the pack read back differently")
        name = f"{pid}-{version}.zip"
        (packs_dir / name).write_bytes(data)
        items.append(
            {
                "id": pid,
                "kind": kind,
                "name": plain(meta["name"]),
                "description": plain(meta["description"]),
                "category": row["category"],
                "version": version,
                "tier": tier,
                "license": lic,
                "author": {"name": author.get("name", ""), "url": author.get("url", "")},
                "homepage": homepage,
                "count": count,
                "skipped": skipped,
                "featured": bool(row.get("featured")),
                "download": {
                    "url": f"packs/{name}",
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "size": len(data),
                },
            }
        )
    return {
        "format": "eve-store-index",
        "spec": 1,
        "updated": UPDATED,
        "items": sorted(items, key=lambda i: (i["kind"], i["category"], i["id"])),
    }


def notices(index: dict[str, Any]) -> str:
    """The list of third-party works inside the packs (kept next to the catalog)."""
    works: dict[tuple[str, str, str], list[str]] = {}
    for item in index["items"]:
        key = (item["author"]["name"], item["author"]["url"], item["license"])
        works.setdefault(key, []).append(item["id"])
    lines = [
        "# Eve Store: third-party works inside the packs",
        "",
        "Every pack copies the text of the work named below. The licence text of the original",
        "author is kept in each pack (`LICENSE.txt`). Generated by the catalog builder script.",
        "",
        "| Work | Author | Licence | Packs |",
        "|------|--------|---------|-------|",
    ]
    for (name, url, lic), ids in sorted(works.items()):
        lines.append(f"| {url} | {name} | {lic} | {len(ids)} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--selection", type=Path, default=Path(__file__).with_name("selection.json")
    )
    parser.add_argument(
        "--bundle",
        type=Path,
        help="also write the copy that ships inside Eve (the whole index, the small packs)",
    )
    parser.add_argument("--bundle-max-kb", type=int, default=600)
    args = parser.parse_args()
    selection = json.loads(args.selection.read_text(encoding="utf-8"))["items"]
    index = build(args.source, args.out, selection)
    (args.out / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    total = sum(i["download"]["size"] for i in index["items"])
    if args.bundle:
        # Only what this script writes is removed, never the whole folder it was given.
        for old in (args.bundle / "packs").glob("*.zip"):
            old.unlink()
        (args.bundle / "packs").mkdir(parents=True, exist_ok=True)
        shutil.copy(args.out / "index.json", args.bundle / "index.json")
        (args.bundle / "NOTICES.md").write_text(notices(index), encoding="utf-8")
        kept = 0
        for item in index["items"]:
            if item["download"]["size"] <= args.bundle_max_kb * 1000:
                shutil.copy(
                    args.out / item["download"]["url"], args.bundle / item["download"]["url"]
                )
                kept += 1
        print(f"bundled copy: {kept} packs")
    print(f"{len(index['items'])} packs, {total / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
