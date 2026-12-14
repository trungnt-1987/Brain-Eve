// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The round picture of a conversation or of a sender, the way the Zalo app shows it (v0.1.5): the
// photo when there is one, otherwise a coloured circle with the initials (a person) or the group
// glyph (a group). The picture is decoration: the name is always written next to it.
import { Users } from "lucide-react";
import { useState } from "react";

import { brainPath } from "../../api";

const HUES = [4, 24, 42, 142, 172, 200, 226, 262, 292, 330];

function hueOf(seed: string): number {
  let h = 0;
  for (const ch of seed) h = (h * 31 + (ch.codePointAt(0) ?? 0)) >>> 0;
  return HUES[h % HUES.length] ?? 226;
}

/** "Việt Dũng" -> "VD", "Lan" -> "L": the first letters of the first and the last word. */
export function initialsOf(name: string): string {
  const words = name
    .trim()
    .split(/\s+/)
    .filter((w) => /[\p{L}\p{N}]/u.test(w));
  if (words.length === 0) return "?";
  const first = Array.from(words[0] ?? "")[0] ?? "";
  if (words.length === 1) return first.toUpperCase();
  const last = Array.from(words[words.length - 1] ?? "")[0] ?? "";
  return (first + last).toUpperCase();
}

export function Avatar({
  name,
  src = "",
  group = false,
  size = 44,
  className = "",
}: {
  name: string;
  src?: string;
  group?: boolean;
  size?: number;
  className?: string;
}) {
  const [failed, setFailed] = useState(false);
  const photo = src && !failed;
  // Eve's own pictures live under /api and belong to one Brain: the address needs its prefix.
  const url = src.startsWith("/api/") ? brainPath(src) : src;
  return (
    <span
      className={`ib-avatar${className ? ` ${className}` : ""}`}
      style={{
        width: size,
        height: size,
        fontSize: Math.round(size * 0.38),
        ...(photo
          ? {}
          : { background: `hsl(${hueOf(name)} 55% 42%)`, color: "#fff" }),
      }}
      aria-hidden="true"
    >
      {photo ? (
        <img src={url} alt="" loading="lazy" onError={() => setFailed(true)} />
      ) : group ? (
        <Users size={Math.round(size * 0.5)} />
      ) : (
        initialsOf(name)
      )}
    </span>
  );
}
