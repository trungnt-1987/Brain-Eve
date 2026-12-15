// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The last-message line of a conversation row, kept short (v0.1.6): a media message keeps only its
// tag ("[photo]", "[video]": the long address after it says nothing to the owner), any other long
// address shrinks to its site name, and the whole line is cut with "…".

const MAX = 60;
const URL_RE = /https?:\/\/[^\s]+/g;

export function shortPreview(text: string): string {
  let line = text.replace(/\s+/g, " ").trim();
  // "[photo] https://..." -> "[photo]"
  line = line.replace(/^(\[[^\]]{1,20}\])\s+https?:\/\/\S+$/, "$1");
  // another address longer than 30 characters -> "zdn.vn/…"
  line = line.replace(URL_RE, (url) => {
    if (url.length <= 30) return url;
    try {
      return `${new URL(url).hostname.replace(/^www\./, "")}/…`;
    } catch {
      return `${url.slice(0, 27)}…`;
    }
  });
  const chars = Array.from(line);
  return chars.length <= MAX ? line : `${chars.slice(0, MAX - 1).join("")}…`;
}
