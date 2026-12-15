// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// List view of the Second Brain (round 9, T2): a flat, sortable table of the notes the graph
// shows (same group buttons, same search). It is the keyboard and screen-reader way through the
// notes, and the default on a phone (M1).
import { useTranslation } from 'react-i18next';

import { type Column, DataTable } from '../ui/DataTable';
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

interface Props {
  rows: readonly ListRow[];
  selected: string | null;
  onOpen: (path: string) => void;
}

export function NoteList({ rows, selected, onOpen }: Props) {
  const { t } = useTranslation();

  const columns: Column<ListRow>[] = [
    {
      id: 'title',
      header: t('sb.list.title'),
      sort: (r) => r.title,
      cell: (row) => (
        <div className="sb-cell">
          <button type="button" className="sb-list-open" onClick={() => onOpen(row.path)}>
            <i className={`sb-dot cat-${row.color}`} aria-hidden="true" />
            <span>{row.title}</span>
          </button>
          <small title={row.path}>{row.path}</small>
        </div>
      ),
    },
    {
      id: 'group',
      header: t('sb.list.group'),
      width: '130px',
      secondary: true,
      sort: (r) => t(`sb.groups.${r.group}`),
      cell: (r) => t(`sb.groups.${r.group}`),
    },
    {
      id: 'tags',
      header: t('sb.list.tags'),
      width: '150px',
      secondary: true,
      cell: (r) => <span className="sb-list-tags">{r.tags.map((tag) => `#${tag}`).join(' ')}</span>,
    },
    {
      id: 'modified',
      header: t('sb.list.modified'),
      width: '130px',
      secondary: true,
      firstDir: 'desc',
      sort: (r) => r.modifiedAt ?? null,
      cell: (r) => (r.modifiedAt ? formatDate(r.modifiedAt) : ''),
    },
    {
      id: 'links',
      header: t('sb.list.links'),
      width: '96px',
      align: 'end',
      firstDir: 'desc',
      sort: (r) => r.links,
      cell: (r) => r.links,
    },
  ];

  return (
    <div className="sb-list">
      <DataTable<ListRow>
        id="brain-notes"
        label={t('sb.list.caption', { count: rows.length })}
        columns={columns}
        rows={rows as ListRow[]}
        rowKey={(r) => r.path}
        rowClass={(r) => (r.path === selected ? 'dt-current' : '')}
        pageSize={100}
        defaultSort={{ id: 'modified', dir: 'desc' }}
        empty={{ title: t('sb.list.empty') }}
      />
    </div>
  );
}
