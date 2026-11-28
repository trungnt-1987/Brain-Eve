// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Overview cards: their default order and size, and the pure edits the "Customise
// layout" mode makes. The result is saved on the server (round 3: one layout for every
// device); phones always show one column whatever the size.
//
// M9.2 (28/11): the cards sit on a grid of square cells, 24 columns wide (layout version 2).
// Until the owner stretches a card, every card is as tall as its content and the page fits
// the window. Stretching a card gives every card its height in cells, so the one being
// stretched is the only one that changes. Customising is for computers; phones and tablets
// stack the cards. The greeting and the quick question box can be switched off too.

export const CARD_IDS = ['todo', 'reminders', 'bots', 'system', 'notes'] as const;
export type CardId = (typeof CARD_IDS)[number];

export const LAYOUT_VERSION = 2;
export const COLUMNS = 24;
/** A card is at least a quarter of the width. */
export const MIN_SPAN = 6;
export const MIN_ROWS = 3;
export const MAX_ROWS = 40;
/** Rows a card gets when it is shown again on a grid where the others have heights. */
export const DEFAULT_ROWS = 6;

export interface CardLayout {
  id: CardId;
  /** Columns of the 24-column grid, MIN_SPAN to 24. */
  span: number;
  hidden: boolean;
  /** Height in square cells, or undefined: as tall as the content needs. */
  rows?: number;
}

export interface OverviewParts {
  greeting: boolean;
  ask: boolean;
}

export const DEFAULT_PARTS: Readonly<OverviewParts> = { greeting: true, ask: true };

/** Two rows that fit one screen: three cards, then the system beside the notes (M9.2, 28/11). */
export const DEFAULT_LAYOUT: readonly CardLayout[] = [
  { id: 'todo', span: 8, hidden: false },
  { id: 'reminders', span: 8, hidden: false },
  { id: 'bots', span: 8, hidden: false },
  { id: 'system', span: 10, hidden: false },
  { id: 'notes', span: 14, hidden: false },
];

/** The first default (M9 PR3), in twelfths. A saved copy of it was never a choice. */
const FIRST_DEFAULT_V1: readonly [CardId, number][] = [
  ['todo', 7],
  ['reminders', 5],
  ['bots', 7],
  ['system', 5],
  ['notes', 12],
];

const isCard = (value: unknown): value is CardId => CARD_IDS.includes(value as CardId);
const isInt = (value: unknown, min: number, max: number): value is number =>
  Number.isInteger(value) && (value as number) >= min && (value as number) <= max;

export function clampSpan(span: number): number {
  return Math.min(COLUMNS, Math.max(MIN_SPAN, Math.round(span)));
}

export function clampRows(rows: number): number {
  return Math.min(MAX_ROWS, Math.max(MIN_ROWS, Math.round(rows)));
}

function isFirstDefault(saved: readonly Partial<CardLayout>[]): boolean {
  return (
    saved.length === FIRST_DEFAULT_V1.length &&
    saved.every((c, i) => c.id === FIRST_DEFAULT_V1[i]?.[0] && c.span === FIRST_DEFAULT_V1[i]?.[1] && !c.hidden)
  );
}

/**
 * A saved layout made whole: unknown entries dropped, missing cards added at their default.
 * Version 1 layouts (twelfths, no heights) are read in 24ths.
 */
export function normalize(
  saved: readonly Partial<CardLayout>[] | null | undefined,
  version: number = LAYOUT_VERSION,
): CardLayout[] {
  if (!saved || (version === 1 && isFirstDefault(saved))) return DEFAULT_LAYOUT.map((c) => ({ ...c }));
  const seen = new Set<CardId>();
  const result: CardLayout[] = [];
  for (const entry of saved) {
    if (!isCard(entry.id) || seen.has(entry.id)) continue;
    seen.add(entry.id);
    const fallback = DEFAULT_LAYOUT.find((d) => d.id === entry.id)?.span ?? 12;
    const span =
      version === 1
        ? isInt(entry.span, 3, 12)
          ? entry.span * 2
          : fallback
        : isInt(entry.span, MIN_SPAN, COLUMNS)
          ? entry.span
          : fallback;
    const card: CardLayout = { id: entry.id, span, hidden: entry.hidden === true };
    if (version !== 1 && isInt(entry.rows, MIN_ROWS, MAX_ROWS)) card.rows = entry.rows;
    result.push(card);
  }
  for (const card of DEFAULT_LAYOUT) if (!seen.has(card.id)) result.push({ ...card });
  // Heights are all or nothing: once one card has its own, every card has one.
  if (hasHeights(result)) return result.map((c) => (c.rows === undefined ? { ...c, rows: DEFAULT_ROWS } : c));
  return result;
}

export function normalizeParts(saved: Partial<OverviewParts> | null | undefined): OverviewParts {
  return { greeting: saved?.greeting !== false, ask: saved?.ask !== false };
}

export function hasHeights(layout: readonly CardLayout[]): boolean {
  return layout.some((c) => c.rows !== undefined);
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
export function place(layout: readonly CardLayout[], id: CardId, target: CardId, after: boolean): CardLayout[] {
  if (id === target) return [...layout];
  const next = layout.filter((c) => c.id !== id);
  const card = layout.find((c) => c.id === id);
  const at = next.findIndex((c) => c.id === target);
  if (!card || at < 0) return [...layout];
  next.splice(after ? at + 1 : at, 0, card);
  return next;
}

export function update(
  layout: readonly CardLayout[],
  id: CardId,
  patch: Partial<Omit<CardLayout, 'id'>>,
): CardLayout[] {
  return layout.map((c) => (c.id === id ? { ...c, ...patch } : c));
}

/**
 * Give every card a height in cells from the size it has on screen, so the next stretch
 * changes only the card being stretched. `shown` maps a card to its height in cells.
 */
export function pinHeights(layout: readonly CardLayout[], shown: Partial<Record<CardId, number>>): CardLayout[] {
  return layout.map((c) => (c.rows !== undefined ? c : { ...c, rows: clampRows(shown[c.id] ?? DEFAULT_ROWS) }));
}

/** Resize one card to whole columns and whole cells. */
export function resize(layout: readonly CardLayout[], id: CardId, span: number, rows: number): CardLayout[] {
  return update(layout, id, { span: clampSpan(span), rows: clampRows(rows) });
}

export function sameLayout(a: readonly CardLayout[], b: readonly CardLayout[]): boolean {
  return (
    a.length === b.length &&
    a.every((c, i) => c.id === b[i]?.id && c.span === b[i]?.span && c.hidden === b[i]?.hidden && c.rows === b[i]?.rows)
  );
}

export function sameParts(a: OverviewParts, b: OverviewParts): boolean {
  return a.greeting === b.greeting && a.ask === b.ask;
}
