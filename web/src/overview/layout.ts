// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Overview cards: their default order and size, and the pure edits the "Customise
// layout" mode makes. The result is saved on the server (round 3: one layout for every
// device); phones always show one column whatever the size.
//
// M9.2 (28/11): a card is any whole number of the 12 columns wide from 3, and its height is
// either its content's or set in steps of 20 px, so cards line up on the same marks when the
// owner stretches them. The greeting and the quick question box can be switched off too.

export const CARD_IDS = ['todo', 'reminders', 'bots', 'system', 'notes'] as const;
export type CardId = (typeof CARD_IDS)[number];

export const COLUMNS = 12;
export const MIN_SPAN = 3;
/** Heights snap to this many px. */
export const HEIGHT_STEP = 20;
export const MIN_HEIGHT = 120;
export const MAX_HEIGHT = 1200;

export interface CardLayout {
  id: CardId;
  /** Columns of the 12-column grid, MIN_SPAN to 12. */
  span: number;
  hidden: boolean;
  /** Height in px (a HEIGHT_STEP mark), or undefined: as tall as the content needs. */
  height?: number;
}

export interface OverviewParts {
  greeting: boolean;
  ask: boolean;
}

export const DEFAULT_PARTS: Readonly<OverviewParts> = {
  greeting: true,
  ask: true,
};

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

export function clampSpan(span: number): number {
  return Math.min(COLUMNS, Math.max(MIN_SPAN, Math.round(span)));
}

/** The nearest HEIGHT_STEP mark, kept between MIN_HEIGHT and MAX_HEIGHT. */
export function snapHeight(px: number): number {
  const snapped = Math.round(px / HEIGHT_STEP) * HEIGHT_STEP;
  return Math.min(MAX_HEIGHT, Math.max(MIN_HEIGHT, snapped));
}

const isSpan = (value: unknown): value is number =>
  Number.isInteger(value) && (value as number) >= MIN_SPAN && (value as number) <= COLUMNS;
const isHeight = (value: unknown): value is number =>
  Number.isInteger(value) &&
  (value as number) >= MIN_HEIGHT &&
  (value as number) <= MAX_HEIGHT &&
  (value as number) % HEIGHT_STEP === 0;

/** A saved layout made whole: unknown entries dropped, missing cards added at their default. */
export function normalize(saved: readonly Partial<CardLayout>[] | null | undefined): CardLayout[] {
  const seen = new Set<CardId>();
  const result: CardLayout[] = [];
  for (const entry of saved ?? []) {
    if (!isCard(entry.id) || seen.has(entry.id)) continue;
    seen.add(entry.id);
    const fallback = DEFAULT_LAYOUT.find((d) => d.id === entry.id)?.span ?? 6;
    const card: CardLayout = {
      id: entry.id,
      span: isSpan(entry.span) ? entry.span : fallback,
      hidden: entry.hidden === true,
    };
    if (isHeight(entry.height)) card.height = entry.height;
    result.push(card);
  }
  for (const card of DEFAULT_LAYOUT) if (!seen.has(card.id)) result.push({ ...card });
  if (sameLayout(result, FIRST_DEFAULT)) return DEFAULT_LAYOUT.map((c) => ({ ...c }));
  return result;
}

export function normalizeParts(saved: Partial<OverviewParts> | null | undefined): OverviewParts {
  return { greeting: saved?.greeting !== false, ask: saved?.ask !== false };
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
  return layout.map((c) => {
    if (c.id !== id) return c;
    const next: CardLayout = { ...c, ...patch };
    if (next.height === undefined) delete next.height;
    return next;
  });
}

/** Resize a card: width in whole columns, height on a HEIGHT_STEP mark (undefined: automatic). */
export function resize(
  layout: readonly CardLayout[],
  id: CardId,
  span: number,
  height: number | undefined,
): CardLayout[] {
  return update(layout, id, {
    span: clampSpan(span),
    height: height === undefined ? undefined : snapHeight(height),
  });
}

export function sameLayout(a: readonly CardLayout[], b: readonly CardLayout[]): boolean {
  return (
    a.length === b.length &&
    a.every(
      (c, i) => c.id === b[i]?.id && c.span === b[i]?.span && c.hidden === b[i]?.hidden && c.height === b[i]?.height,
    )
  );
}

export function sameParts(a: OverviewParts, b: OverviewParts): boolean {
  return a.greeting === b.greeting && a.ask === b.ask;
}
