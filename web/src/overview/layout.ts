// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Overview cards: their default order and size, and the pure edits the "Customise
// layout" mode makes. The result is saved on the server (round 3: one layout for every
// device); phones always show one column whatever the size.

export const CARD_IDS = ['todo', 'reminders', 'bots', 'system', 'notes'] as const;
export type CardId = (typeof CARD_IDS)[number];

export const SPANS = [4, 5, 6, 7, 8, 12] as const;
export type Span = (typeof SPANS)[number];

export interface CardLayout {
  id: CardId;
  span: Span;
  hidden: boolean;
}

/** Two rows that fit one screen: three cards, then the system beside the notes (M9.2, 28/11). */
export const DEFAULT_LAYOUT: readonly CardLayout[] = [
  { id: 'todo', span: 4, hidden: false },
  { id: 'reminders', span: 4, hidden: false },
  { id: 'bots', span: 4, hidden: false },
  { id: 'system', span: 5, hidden: false },
  { id: 'notes', span: 7, hidden: false },
];

/** The first default (M9 PR3). A saved copy of it was never a choice, so it follows the new one. */
const FIRST_DEFAULT: readonly CardLayout[] = [
  { id: 'todo', span: 7, hidden: false },
  { id: 'reminders', span: 5, hidden: false },
  { id: 'bots', span: 7, hidden: false },
  { id: 'system', span: 5, hidden: false },
  { id: 'notes', span: 12, hidden: false },
];

const isCard = (value: unknown): value is CardId => CARD_IDS.includes(value as CardId);
const isSpan = (value: unknown): value is Span => SPANS.includes(value as Span);

/** A saved layout made whole: unknown entries dropped, missing cards added at their default. */
export function normalize(saved: readonly Partial<CardLayout>[] | null | undefined): CardLayout[] {
  const seen = new Set<CardId>();
  const result: CardLayout[] = [];
  for (const entry of saved ?? []) {
    if (!isCard(entry.id) || seen.has(entry.id)) continue;
    seen.add(entry.id);
    const fallback = DEFAULT_LAYOUT.find((d) => d.id === entry.id)?.span ?? 6;
    result.push({
      id: entry.id,
      span: isSpan(entry.span) ? entry.span : fallback,
      hidden: entry.hidden === true,
    });
  }
  for (const card of DEFAULT_LAYOUT) if (!seen.has(card.id)) result.push({ ...card });
  if (sameLayout(result, FIRST_DEFAULT)) return DEFAULT_LAYOUT.map((c) => ({ ...c }));
  return result;
}

/** Move a card one place earlier (-1) or later (+1) among all cards. */
export function move(layout: readonly CardLayout[], id: CardId, step: -1 | 1): CardLayout[] {
  const from = layout.findIndex((c) => c.id === id);
  const to = from + step;
  if (from < 0 || to < 0 || to >= layout.length) return [...layout];
  const next = [...layout];
  const [card] = next.splice(from, 1);
  if (card) next.splice(to, 0, card);
  return next;
}

/** Drop `id` before or after `target` (drag and drop). */
export function place(
  layout: readonly CardLayout[],
  id: CardId,
  target: CardId,
  after: boolean,
): CardLayout[] {
  if (id === target) return [...layout];
  const next = layout.filter((c) => c.id !== id);
  const card = layout.find((c) => c.id === id);
  const at = next.findIndex((c) => c.id === target);
  if (!card || at < 0) return [...layout];
  next.splice(after ? at + 1 : at, 0, card);
  return next;
}

/** The next size in the cycle 4 → 5 → … → 12 → 4. */
export function nextSpan(span: Span): Span {
  return SPANS[(SPANS.indexOf(span) + 1) % SPANS.length] ?? SPANS[0];
}

export function update(
  layout: readonly CardLayout[],
  id: CardId,
  patch: Partial<Omit<CardLayout, 'id'>>,
): CardLayout[] {
  return layout.map((c) => (c.id === id ? { ...c, ...patch } : c));
}

export function sameLayout(a: readonly CardLayout[], b: readonly CardLayout[]): boolean {
  return (
    a.length === b.length &&
    a.every((c, i) => c.id === b[i]?.id && c.span === b[i]?.span && c.hidden === b[i]?.hidden)
  );
}
