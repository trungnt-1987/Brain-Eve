// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// What sits over the graph (v0.0.3 2D, as ma_nguon-mau's doc 03, rewritten): labels of the
// largest folders with their share of the brain (click one to light up its cluster), and the
// strip Cộng sự · Kỹ năng · Quy trình with how many there are (click to open their page).
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { categoryOf } from './groups';

/** At most this many folder labels, as ma_nguon-mau. */
export const MAX_CATEGORIES = 8;

export interface Category {
  key: string;
  name: string;
  count: number;
  pct: number;
  color: number;
}

/** The largest folders of these notes, with their share (whole percent, at least 1 when any). */
export function topCategories(paths: readonly string[], colorOf: (key: string) => number, rootName: string): Category[] {
  const count = new Map<string, number>();
  for (const p of paths) count.set(categoryOf(p), (count.get(categoryOf(p)) ?? 0) + 1);
  const total = paths.length || 1;
  return [...count.entries()]
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .slice(0, MAX_CATEGORIES)
    .map(([key, n]) => ({
      key,
      name: key ? (key.split('/').pop() ?? key) : rootName,
      count: n,
      pct: Math.max(1, Math.round((n * 100) / total)),
      color: colorOf(key),
    }));
}

const OVERLAY_KEY = 'eve.brain.overlay';

function readOverlay(): boolean {
  try {
    return localStorage.getItem(OVERLAY_KEY) !== 'hidden';
  } catch {
    return true;
  }
}

/** Whether the overlay shows: kept in this browser and followed by its other tabs. */
export function useOverlay(): [boolean, (next: boolean) => void] {
  const [shown, setShown] = useState(readOverlay);
  useEffect(() => {
    const changed = (e: StorageEvent) => {
      if (e.key === OVERLAY_KEY || e.key === null) setShown(readOverlay());
    };
    window.addEventListener('storage', changed);
    return () => window.removeEventListener('storage', changed);
  }, []);
  const change = (next: boolean) => {
    setShown(next);
    try {
      if (next) localStorage.removeItem(OVERLAY_KEY);
      else localStorage.setItem(OVERLAY_KEY, 'hidden');
    } catch {
      // private window: the choice lasts until the page is reloaded
    }
  };
  return [shown, change];
}

export type CapKind = 'agents' | 'skills' | 'workflows';
export type Caps = Record<CapKind, number>;

export function GraphCategories({ items, focus, onFocus }: { items: Category[]; focus: string | null; onFocus: (key: string | null) => void }) {
  const { t } = useTranslation();
  if (items.length === 0) return null;
  return (
    <ul className="sb-cats" aria-label={t('sb.graph.cats')}>
      {items.map((c) => (
        <li key={c.key || '/'}>
          <button
            type="button"
            aria-pressed={focus === c.key}
            title={t('sb.graph.catTitle', { name: c.key || c.name, count: c.count, pct: c.pct })}
            onClick={() => onFocus(focus === c.key ? null : c.key)}
          >
            <span className="sb-cat-dot" style={{ background: `var(--cat-${c.color})` }} aria-hidden="true" />
            <span className="sb-cat-name">{c.name}</span>
            <span className="sb-cat-n">
              {c.count} · {c.pct}%
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

export function GraphCaps({ caps, onOpen }: { caps: Caps | null; onOpen: (kind: CapKind) => void }) {
  const { t } = useTranslation();
  if (!caps) return null;
  return (
    <nav className="sb-caps" aria-label={t('sb.graph.caps')}>
      {(['agents', 'skills', 'workflows'] as const).map((kind) => (
        <button key={kind} type="button" onClick={() => onOpen(kind)}>
          <strong>{caps[kind]}</strong> {t(`sb.graph.${kind}`)}
        </button>
      ))}
    </nav>
  );
}
