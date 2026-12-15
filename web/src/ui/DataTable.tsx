// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The shared data table (v0.1.9, doc 07 section 10, UI-021): sticky column heads, sortable
// columns (buttons with aria-sort), three row densities remembered per table on this device,
// pick several rows for a bulk action bar, pages of rows, and the loading, empty and error
// states. Screens give it columns and rows; it holds no data of its own.
import { ArrowDown, ArrowUp, ArrowUpDown, ChevronLeft, ChevronRight, CircleAlert, Inbox } from 'lucide-react';
import { type ReactNode, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import './datatable.css';

export type Density = 'compact' | 'medium' | 'comfortable';
export const DENSITIES: readonly Density[] = ['compact', 'medium', 'comfortable'];
const DENSITY_KEY = (table: string) => `eve.table.${table}.density`;

/** The density chosen for one table, kept on this device (A4: default Vừa, per table). */
export function useTableDensity(table: string): [Density, (next: Density) => void] {
  const [density, setDensity] = useState<Density>(() => {
    try {
      const saved = window.localStorage.getItem(DENSITY_KEY(table));
      return (DENSITIES as readonly string[]).includes(saved ?? '') ? (saved as Density) : 'medium';
    } catch {
      return 'medium';
    }
  });
  const choose = (next: Density) => {
    setDensity(next);
    try {
      window.localStorage.setItem(DENSITY_KEY(table), next);
    } catch {
      // Private mode or a full store: the choice lasts until the page is closed.
    }
  };
  return [density, choose];
}

export function DensitySwitch({ value, onChange }: { value: Density; onChange: (next: Density) => void }) {
  const { t } = useTranslation();
  return (
    <div className="seg dt-density" role="group" aria-label={t('table.density.label')}>
      {DENSITIES.map((d) => (
        <button key={d} type="button" aria-pressed={value === d} onClick={() => onChange(d)}>
          {t(`table.density.${d}`)}
        </button>
      ))}
    </div>
  );
}

export interface Column<T> {
  id: string;
  header: string;
  cell: (row: T) => ReactNode;
  /** The order a first click gives: dates and counts start with the largest ('desc'). */
  firstDir?: 'asc' | 'desc';
  /** A value to sort by; columns without one cannot be sorted. */
  sort?: (row: T) => string | number | null;
  align?: 'start' | 'end';
  /** CSS width of the column, such as "120px" or "30%". */
  width?: string;
  /** Hidden on phones and narrow windows (≤ 820 px). */
  secondary?: boolean;
}

type Direction = 'asc' | 'desc';

interface Props<T> {
  /** Names the table for its saved density, such as "tasks". */
  id: string;
  label: string;
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  rowClass?: (row: T) => string;
  state?: 'loading' | 'error' | 'ready';
  onRetry?: () => void;
  empty?: { title: string; hint?: string; action?: ReactNode };
  /** Tick boxes in the first column and a bar of actions for the rows ticked. */
  bulk?: (picked: T[], clear: () => void) => ReactNode;
  pageSize?: number;
  /** Tools on the left of the density switch (filters, search). */
  toolbar?: ReactNode;
  defaultSort?: { id: string; dir: Direction };
}

function compare(a: string | number | null, b: string | number | null): number {
  if (a === b) return 0;
  // Empty values go last whichever way the column is sorted.
  if (a === null || a === '') return 1;
  if (b === null || b === '') return -1;
  if (typeof a === 'number' && typeof b === 'number') return a - b;
  return String(a).localeCompare(String(b), 'vi', { numeric: true, sensitivity: 'base' });
}

export function DataTable<T>({
  id,
  label,
  columns,
  rows,
  rowKey,
  rowClass,
  state = 'ready',
  onRetry,
  empty,
  bulk,
  pageSize = 25,
  toolbar,
  defaultSort,
}: Props<T>) {
  const { t } = useTranslation();
  const [density, setDensity] = useTableDensity(id);
  const [sort, setSort] = useState<{ id: string; dir: Direction } | null>(defaultSort ?? null);
  const [page, setPage] = useState(0);
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set());
  const allBox = useRef<HTMLInputElement>(null);

  const sorted = useMemo(() => {
    if (!sort) return rows;
    const column = columns.find((c) => c.id === sort.id);
    if (!column?.sort) return rows;
    const by = column.sort;
    const asc = sort.dir === 'asc';
    const out = [...rows].sort((a, b) => {
      const va = by(a);
      const vb = by(b);
      if (va === null || va === '' || vb === null || vb === '') return compare(va, vb);
      return asc ? compare(va, vb) : compare(vb, va);
    });
    return out;
  }, [rows, columns, sort]);

  const pages = Math.max(1, Math.ceil(sorted.length / pageSize));
  const current = Math.min(page, pages - 1);
  const shown = sorted.slice(current * pageSize, current * pageSize + pageSize);

  // Rows that left the list (finished, deleted, filtered out) leave the selection too.
  const keys = useMemo(() => new Set(rows.map(rowKey)), [rows, rowKey]);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setPicked((p) => {
      const kept = [...p].filter((k) => keys.has(k));
      return kept.length === p.size ? p : new Set(kept);
    });
  }, [keys]);

  const shownKeys = shown.map(rowKey);
  const pickedHere = shownKeys.filter((k) => picked.has(k)).length;
  useEffect(() => {
    if (allBox.current) allBox.current.indeterminate = pickedHere > 0 && pickedHere < shownKeys.length;
  }, [pickedHere, shownKeys.length]);

  const toggle = (key: string, on: boolean) =>
    setPicked((p) => {
      const next = new Set(p);
      if (on) next.add(key);
      else next.delete(key);
      return next;
    });
  const clear = () => setPicked(new Set());
  const pickedRows = rows.filter((r) => picked.has(rowKey(r)));

  const sortBy = (column: Column<T>) => {
    setPage(0);
    setSort((s) => (s?.id === column.id ? { id: column.id, dir: s.dir === 'asc' ? 'desc' : 'asc' } : { id: column.id, dir: column.firstDir ?? 'asc' }));
  };

  const span = columns.length + (bulk ? 1 : 0);
  const from = sorted.length === 0 ? 0 : current * pageSize + 1;
  const to = Math.min(sorted.length, (current + 1) * pageSize);

  return (
    <div className={`dt dt-${density}`}>
      <div className="dt-tools">
        <div className="dt-tools-left">{toolbar}</div>
        <DensitySwitch value={density} onChange={setDensity} />
      </div>
      {bulk && picked.size > 0 && (
        <div className="dt-bulk" role="region" aria-label={t('table.bulkLabel')}>
          <span aria-live="polite">{t('table.picked', { count: picked.size })}</span>
          <div className="dt-bulk-actions">{bulk(pickedRows, clear)}</div>
          <button type="button" className="secondary dt-bulk-clear" onClick={clear}>
            {t('table.clear')}
          </button>
        </div>
      )}
      <div className="dt-frame">
        <table aria-label={label} aria-busy={state === 'loading' || undefined}>
          <colgroup>
            {bulk && <col style={{ width: '44px' }} />}
            {columns.map((c) => (
              <col key={c.id} className={c.secondary ? 'dt-secondary' : undefined} style={c.width ? { width: c.width } : undefined} />
            ))}
          </colgroup>
          <thead>
            <tr>
              {bulk && (
                <th className="dt-pick" scope="col">
                  <input
                    ref={allBox}
                    type="checkbox"
                    aria-label={t('table.pickPage')}
                    checked={shownKeys.length > 0 && pickedHere === shownKeys.length}
                    disabled={shownKeys.length === 0}
                    onChange={(e) =>
                      setPicked((p) => {
                        const next = new Set(p);
                        for (const k of shownKeys) {
                          if (e.target.checked) next.add(k);
                          else next.delete(k);
                        }
                        return next;
                      })
                    }
                  />
                </th>
              )}
              {columns.map((c) => {
                const active = sort?.id === c.id;
                const aria = active ? (sort.dir === 'asc' ? 'ascending' : 'descending') : c.sort ? 'none' : undefined;
                return (
                  <th
                    key={c.id}
                    scope="col"
                    aria-sort={aria}
                    className={`${c.align === 'end' ? 'dt-end' : ''}${c.secondary ? ' dt-secondary' : ''}`}
                  >
                    {c.sort ? (
                      <button type="button" className="dt-sort" onClick={() => sortBy(c)}>
                        {c.header}
                        {active ? (
                          sort.dir === 'asc' ? (
                            <ArrowUp aria-hidden="true" />
                          ) : (
                            <ArrowDown aria-hidden="true" />
                          )
                        ) : (
                          <ArrowUpDown aria-hidden="true" className="dt-sort-idle" />
                        )}
                      </button>
                    ) : (
                      c.header
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {state === 'loading' &&
              [0, 1, 2].map((n) => (
                <tr key={`sk${n}`} className="dt-skeleton" aria-hidden="true">
                  {bulk && <td />}
                  {columns.map((c) => (
                    <td key={c.id} className={c.secondary ? 'dt-secondary' : undefined}>
                      <span />
                    </td>
                  ))}
                </tr>
              ))}
            {state === 'error' && (
              <tr>
                <td colSpan={span} className="dt-state">
                  <CircleAlert aria-hidden="true" className="dt-state-icon err" />
                  <p role="alert">{t('table.loadError')}</p>
                  {onRetry && (
                    <button type="button" className="secondary" onClick={onRetry}>
                      {t('table.retry')}
                    </button>
                  )}
                </td>
              </tr>
            )}
            {state === 'ready' && rows.length === 0 && (
              <tr>
                <td colSpan={span} className="dt-state">
                  <Inbox aria-hidden="true" className="dt-state-icon" />
                  <p className="dt-state-title">{empty?.title ?? t('table.empty')}</p>
                  {empty?.hint && <p className="muted">{empty.hint}</p>}
                  {empty?.action}
                </td>
              </tr>
            )}
            {state === 'ready' &&
              shown.map((row) => {
                const key = rowKey(row);
                const on = picked.has(key);
                return (
                  <tr key={key} className={`${on ? 'dt-picked ' : ''}${rowClass?.(row) ?? ''}`}>
                    {bulk && (
                      <td className="dt-pick">
                        <input
                          type="checkbox"
                          checked={on}
                          aria-label={t('table.pickRow', { n: shownKeys.indexOf(key) + 1 + current * pageSize })}
                          onChange={(e) => toggle(key, e.target.checked)}
                        />
                      </td>
                    )}
                    {columns.map((c) => (
                      <td
                        key={c.id}
                        className={`${c.align === 'end' ? 'dt-end' : ''}${c.secondary ? ' dt-secondary' : ''}`}
                      >
                        {c.cell(row)}
                      </td>
                    ))}
                  </tr>
                );
              })}
          </tbody>
        </table>
      </div>
      {state === 'ready' && sorted.length > pageSize && (
        <nav className="dt-pages" aria-label={t('table.pages')}>
          <span>{t('table.showing', { from, to, total: sorted.length })}</span>
          <button type="button" className="secondary" disabled={current === 0} onClick={() => setPage(current - 1)}>
            <ChevronLeft aria-hidden="true" />
            {t('table.prev')}
          </button>
          <button
            type="button"
            className="secondary"
            disabled={current >= pages - 1}
            onClick={() => setPage(current + 1)}
          >
            {t('table.next')}
            <ChevronRight aria-hidden="true" />
          </button>
        </nav>
      )}
    </div>
  );
}
