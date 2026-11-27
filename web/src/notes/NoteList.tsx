// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// List view of the Second Brain (round 9, T2): a flat, sortable table of the notes the graph
// shows (same group buttons, same search). It is the keyboard and screen-reader way through the
// notes, and the default on a phone (M1).
import { ArrowDown, ArrowUp } from 'lucide-react';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { formatDate } from '../ui/datetime';
import type { GroupId } from './groups';

export interface ListRow {
  path: string;
  title: string;
  group: GroupId;
  color: number;
  tags: readonly string[];
  modifiedAt: string | null | undefined;
  links: number;
}

type SortKey = 'title' | 'group' | 'modified' | 'links';

interface Props {
  rows: readonly ListRow[];
  selected: string | null;
  onOpen: (path: string) => void;
}

const SORT_KEY = 'eve.brain.sort';

function loadSort(): { key: SortKey; up: boolean } {
  try {
    const raw = JSON.parse(localStorage.getItem(SORT_KEY) ?? 'null') as { key?: unknown; up?: unknown } | null;
    if (raw && ['title', 'group', 'modified', 'links'].includes(String(raw.key))) {
      return { key: raw.key as SortKey, up: raw.up === true };
    }
  } catch {
    // nothing stored, or storage blocked
  }
  return { key: 'modified', up: false };
}

export function NoteList({ rows, selected, onOpen }: Props) {
  const { t } = useTranslation();
  const [sort, setSort] = useState(loadSort);

  const sorted = useMemo(() => {
    const out = [...rows];
    const by = (a: ListRow, b: ListRow): number => {
      switch (sort.key) {
        case 'group':
          return a.group.localeCompare(b.group) || a.title.localeCompare(b.title, 'vi');
        case 'modified':
          return (a.modifiedAt ?? '').localeCompare(b.modifiedAt ?? '') || a.title.localeCompare(b.title, 'vi');
        case 'links':
          return a.links - b.links || a.title.localeCompare(b.title, 'vi');
        default:
          return a.title.localeCompare(b.title, 'vi');
      }
    };
    out.sort((a, b) => (sort.up ? by(a, b) : by(b, a)));
    return out;
  }, [rows, sort]);

  function sortBy(key: SortKey) {
    // A new column starts in its natural order: names A to Z, the rest largest or newest first.
    const next = sort.key === key ? { key, up: !sort.up } : { key, up: key === 'title' || key === 'group' };
    setSort(next);
    try {
      localStorage.setItem(SORT_KEY, JSON.stringify(next));
    } catch {
      // the order then lasts until the page is reloaded
    }
  }

  const head = (key: SortKey, label: string) => {
    const on = sort.key === key;
    return (
      <th scope="col" aria-sort={on ? (sort.up ? 'ascending' : 'descending') : 'none'}>
        <button type="button" onClick={() => sortBy(key)}>
          {label}
          {on && (sort.up ? <ArrowUp aria-hidden="true" /> : <ArrowDown aria-hidden="true" />)}
        </button>
      </th>
    );
  };

  if (rows.length === 0) return <p className="sb-list-empty">{t('sb.list.empty')}</p>;

  return (
    <div className="sb-list">
      <table className="sb-table">
        <caption className="visually-hidden">{t('sb.list.caption', { count: rows.length })}</caption>
        <thead>
          <tr>
            {head('title', t('sb.list.title'))}
            {head('group', t('sb.list.group'))}
            <th scope="col">{t('sb.list.tags')}</th>
            {head('modified', t('sb.list.modified'))}
            {head('links', t('sb.list.links'))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((row) => (
            <tr key={row.path} aria-current={row.path === selected ? 'true' : undefined}>
              <td>
                <button type="button" className="sb-list-open" onClick={() => onOpen(row.path)}>
                  <i className={`sb-dot cat-${row.color}`} aria-hidden="true" />
                  <span>{row.title}</span>
                </button>
                <small>{row.path}</small>
              </td>
              <td>{t(`sb.groups.${row.group}`)}</td>
              <td className="sb-list-tags">{row.tags.map((tag) => `#${tag}`).join(' ')}</td>
              <td>{row.modifiedAt ? formatDate(row.modifiedAt) : ''}</td>
              <td className="sb-num">{row.links}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
