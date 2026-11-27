// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Filtering the graph as the owner types (round 9, T1): by title, path and #tag, without
// accents, so "nguong" finds "Ngưỡng". Full-text search stays on the server.

/** Lower case without Vietnamese accents. */
export function fold(text: string): string {
  return text
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/đ/g, 'd')
    .replace(/Đ/g, 'D')
    .toLowerCase();
}

export interface Searchable {
  id: string;
  title: string;
  tags: readonly string[];
}

/** Words to find; "#tag" words must match a tag exactly (without accents). */
export function parseQuery(query: string): { words: string[]; tags: string[] } {
  const words: string[] = [];
  const tags: string[] = [];
  for (const part of fold(query).split(/\s+/)) {
    if (!part) continue;
    if (part.startsWith('#') && part.length > 1) tags.push(part.slice(1));
    else words.push(part);
  }
  return { words, tags };
}

/** True when every word is in the title or path and every #tag is one of the note's tags. */
export function matches(item: Searchable, query: ReturnType<typeof parseQuery>): boolean {
  const hay = fold(`${item.title} ${item.id}`);
  const tags = item.tags.map(fold);
  return query.words.every((w) => hay.includes(w)) && query.tags.every((t) => tags.includes(t));
}

/** Best matches first: title starts with the query, then title contains it, then the rest. */
export function rank<T extends Searchable>(items: readonly T[], query: string, limit = 8): T[] {
  const parsed = parseQuery(query);
  if (!parsed.words.length && !parsed.tags.length) return [];
  const first = parsed.words[0] ?? '';
  const score = (item: T) => {
    const title = fold(item.title);
    return title.startsWith(first) ? 0 : title.includes(first) ? 1 : 2;
  };
  return items
    .filter((item) => matches(item, parsed))
    .sort((a, b) => score(a) - score(b) || a.title.localeCompare(b.title, 'vi'))
    .slice(0, limit);
}
