// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The search box on the graph (mockup v4, round 9 T1): typing filters the graph by name, folder
// and #tag at once; the last row runs the server's full-text search. "/" jumps here from
// anywhere on the page. It is a combobox, so the arrow keys and Enter work without a mouse.
import { FileSearch, Search } from 'lucide-react';
import { forwardRef, useId, useImperativeHandle, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { SearchHit } from '../brainApi';
import { GROUPS, type GroupId } from './groups';

export interface ResultRow {
  id: string;
  title: string;
  path: string;
  color: number;
}

interface Props {
  query: string;
  onQuery: (query: string) => void;
  results: readonly ResultRow[];
  /** Full-text hits, after "Search in content". */
  hits: readonly SearchHit[] | null;
  onSearchContent: () => void;
  onOpen: (path: string) => void;
  shown: ReadonlySet<GroupId>;
  onToggleGroup: (group: GroupId) => void;
  counts: ReadonlyMap<GroupId, number>;
}

export interface GraphSearchHandle {
  focus: () => void;
}

export const GraphSearch = forwardRef<GraphSearchHandle, Props>(function GraphSearch(props, ref) {
  const { query, onQuery, results, hits, onSearchContent, onOpen, shown, onToggleGroup, counts } = props;
  const { t } = useTranslation();
  const input = useRef<HTMLInputElement>(null);
  const listId = useId();
  const [active, setActive] = useState(0);
  const [closed, setClosed] = useState(false);

  useImperativeHandle(ref, () => ({ focus: () => input.current?.focus() }), []);

  // Rows: the local matches, then either the content hits or the "search in content" row.
  type Row = { kind: 'note'; path: string } | { kind: 'content' };
  const rows: Row[] = hits
    ? hits.map((h) => ({ kind: 'note' as const, path: h.path }))
    : [...results.map((r) => ({ kind: 'note' as const, path: r.path })), { kind: 'content' as const }];
  const open = query.trim() !== '' && !closed;
  const current = Math.min(active, rows.length - 1);

  function choose(row: Row | undefined) {
    if (!row) return;
    if (row.kind === 'content') onSearchContent();
    else {
      onOpen(row.path);
      setClosed(true);
    }
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      setClosed(false);
      const step = e.key === 'ArrowDown' ? 1 : -1;
      setActive((current + step + rows.length) % rows.length);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      choose(rows[current]);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      if (query) onQuery('');
      else input.current?.blur();
    }
  }

  return (
    <div className="sb-search">
      <div className="sb-box">
        <Search aria-hidden="true" />
        <input
          ref={input}
          role="combobox"
          aria-label={t('sb.search.label')}
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={open ? `${listId}-${current}` : undefined}
          placeholder={t('sb.search.placeholder')}
          autoComplete="off"
          spellCheck={false}
          value={query}
          onChange={(e) => {
            onQuery(e.target.value);
            setActive(0);
            setClosed(false);
          }}
          onKeyDown={onKeyDown}
          onFocus={() => setClosed(false)}
        />
        <kbd aria-hidden="true">/</kbd>
      </div>
      <div className="chips sb-chips" role="group" aria-label={t('sb.groups.label')}>
        {GROUPS.filter((g) => (counts.get(g) ?? 0) > 0).map((g) => (
          <button key={g} type="button" aria-pressed={shown.has(g)} onClick={() => onToggleGroup(g)}>
            {t(`sb.groups.${g}`)}
            <span className="sb-chip-n">{counts.get(g)}</span>
          </button>
        ))}
      </div>
      {open && (
        <ul className="sb-results" id={listId} role="listbox" aria-label={t('sb.search.results')}>
          {rows.map((row, i) => {
            const selected = i === current;
            if (row.kind === 'content') {
              return (
                <li
                  key="content"
                  id={`${listId}-${i}`}
                  role="option"
                  aria-selected={selected}
                  className="sb-row-content"
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => choose(row)}
                >
                  <FileSearch aria-hidden="true" />
                  {t('sb.search.inContent', { query: query.trim() })}
                </li>
              );
            }
            const local = results.find((r) => r.path === row.path);
            const hit = hits?.find((h) => h.path === row.path);
            return (
              <li
                key={row.path}
                id={`${listId}-${i}`}
                role="option"
                aria-selected={selected}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => choose(row)}
              >
                <i className={`sb-dot cat-${local?.color ?? 'x'}`} aria-hidden="true" />
                <span className="sb-row-main">
                  <span>{local?.title ?? hit?.title ?? row.path}</span>
                  {hit?.snippet && <small className="sb-snippet">{hit.snippet}</small>}
                </span>
                <small>{row.path}</small>
              </li>
            );
          })}
          {hits && hits.length === 0 && (
            <li className="sb-none" role="presentation">
              {t('sb.search.noneInContent')}
            </li>
          )}
          {!hits && results.length === 0 && (
            <li className="sb-none" role="presentation">
              {t('sb.search.noneByName')}
            </li>
          )}
        </ul>
      )}
    </div>
  );
});
