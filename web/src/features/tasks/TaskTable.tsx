// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The "Danh sách" view of Nhiệm vụ on a computer or tablet (UI/UX phase 2): one shared table
// with sortable columns, three densities remembered for this table, and bulk actions for the
// picked rows. The round tick marks a task done; the square box picks the row. The title opens
// the card's drawer, as on the board. A phone keeps its own lists.
import { AlertTriangle, Bot, CircleCheck, Circle } from 'lucide-react';
import type { KeyboardEvent, ReactNode } from 'react';
import { useTranslation } from 'react-i18next';

import { DataTable, type Column } from '../../ui/DataTable';
import type { Project } from '../projects/api';
import { ProjectLabel } from '../projects/labels';
import { COLUMNS, type Card, type ColumnId } from './api';
import { dueText } from './CardFace';
import { isOverdue } from './dates';

interface Props {
  cards: Card[];
  now: Date;
  timeZone: string;
  projects: ReadonlyMap<string, Project>;
  /** Hide the project column (the table already shows one project). */
  oneProject: boolean;
  openId: string | null;
  state: 'loading' | 'error' | 'ready';
  onRetry: () => void;
  onOpen: (id: string) => void;
  onKey: (card: Card) => (event: KeyboardEvent<HTMLButtonElement>) => void;
  onTick: (card: Card, done: boolean) => void;
  /** "Xoá" on the ticked rows: one question and one Undo for all of them. ``done`` unticks
   * the rows once the owner said yes. */
  onDoneMany: (cards: Card[]) => void;
  onDeleteMany: (cards: Card[], done: () => void) => void;
  toolbar?: ReactNode;
}

const PRIORITY = { high: 0, normal: 1, low: 2 } as const;

export function TaskTable({ cards, now, timeZone, projects, oneProject, openId, state, onRetry, onOpen, onKey, onTick, onDoneMany, onDeleteMany, toolbar }: Props) {
  const { t } = useTranslation();
  const columnName = (c: ColumnId) => t(`tasks.kanban.columns.${c}`);

  const columns: Column<Card>[] = [
    {
      id: 'title',
      header: t('tasks.table.task'),
      sort: (c) => c.title,
      cell: (card) => {
        const done = card.column === 'done';
        const eve = card.assignee === 'eve' || card.eve_state;
        return (
          <span className="tk-tcell">
            <button
              type="button"
              className={`tk-tick${done ? ' on' : ''}`}
              aria-pressed={done}
              aria-label={done ? t('tasks.table.untick', { title: card.title }) : t('tasks.table.tick', { title: card.title })}
              onClick={() => onTick(card, !done)}
            >
              {done ? <CircleCheck aria-hidden="true" /> : <Circle aria-hidden="true" />}
            </button>
            <button
              type="button"
              className="tk-ttitle"
              aria-label={t('tasks.card.open', { title: card.title })}
              onClick={() => onOpen(card.id)}
              onKeyDown={onKey(card)}
              title={card.title}
            >
              {card.title}
            </button>
            {card.priority === 'high' && (
              <span className="tk-face-icon tk-high tk-thigh" title={t('tasks.card.high')}>
                <AlertTriangle aria-hidden="true" />
                <span className="visually-hidden">{t('tasks.card.high')}</span>
              </span>
            )}
            {eve && (
              <span className="tk-face-icon tk-eve" title={t('tasks.card.eveQueued')}>
                <Bot aria-hidden="true" />
                <span className="visually-hidden">{t('tasks.card.eveQueued')}</span>
              </span>
            )}
          </span>
        );
      },
    },
    ...(oneProject
      ? []
      : [
          {
            id: 'project',
            header: t('tasks.table.project'),
            width: '160px',
            secondary: true,
            sort: (c: Card) => (c.project_id ? (projects.get(c.project_id)?.name ?? '') : ''),
            cell: (c: Card) => {
              const p = c.project_id ? projects.get(c.project_id) : undefined;
              return p ? <ProjectLabel project={p} /> : <span className="muted">–</span>;
            },
          } satisfies Column<Card>,
        ]),
    // Only where someone was given a task: most boards have no use for the column.
    ...(cards.some((c) => c.member_name)
      ? [
          {
            id: 'person',
            header: t('tasks.drawer.person'),
            width: '130px',
            secondary: true,
            sort: (c: Card) => c.member_name ?? '',
            cell: (c: Card) => (c.member_name ? <span>{c.member_name}</span> : <span className="muted">–</span>),
          } satisfies Column<Card>,
        ]
      : []),
    {
      id: 'status',
      header: t('tasks.table.status'),
      width: '104px',
      sort: (c) => COLUMNS.indexOf(c.column),
      cell: (c) => <span className={`tk-status s-${c.column}`}>{columnName(c.column)}</span>,
    },
    {
      id: 'due',
      header: t('tasks.table.due'),
      width: '112px',
      sort: (c) => c.due_at ?? null,
      cell: (c) => {
        if (!c.due_at) return <span className="muted">–</span>;
        const late = c.column !== 'done' && isOverdue(c, now, timeZone);
        return (
          <span className={late ? 'tk-tdue late' : 'tk-tdue'}>
            {dueText(c, timeZone)}
            {late && <span className="visually-hidden"> {t('tasks.card.overdue')}</span>}
          </span>
        );
      },
    },
    {
      id: 'progress',
      header: t('tasks.table.progress'),
      width: '84px',
      secondary: true,
      align: 'end',
      sort: (c) => {
        const all = c.subtasks ?? [];
        return all.length ? all.filter((s) => s.done).length / all.length : null;
      },
      cell: (c) => {
        const all = c.subtasks ?? [];
        if (!all.length) return <span className="muted">–</span>;
        const done = all.filter((s) => s.done).length;
        return (
          <span title={t('tasks.card.subtasks', { done, total: all.length })}>
            {done}/{all.length}
          </span>
        );
      },
    },
    {
      id: 'labels',
      header: t('tasks.table.labels'),
      width: '150px',
      secondary: true,
      cell: (c) =>
        c.labels.length ? (
          <span className="tk-tlabels">
            {c.labels.map((l) => (
              <span key={l} className="tag">
                {l}
              </span>
            ))}
          </span>
        ) : (
          <span className="muted">–</span>
        ),
    },
    {
      id: 'priority',
      header: t('tasks.table.priority'),
      width: '100px',
      secondary: true,
      sort: (c) => PRIORITY[c.priority],
      cell: (c) => (
        <span className={`tk-prio p-${c.priority}`}>
          {c.priority === 'high' && <AlertTriangle aria-hidden="true" />}
          {t(`tasks.kanban.priority.${c.priority}`)}
        </span>
      ),
    },
  ];

  return (
    <DataTable<Card>
      id="tasks"
      label={t('tasks.table.label')}
      columns={columns}
      rows={cards}
      rowKey={(c) => c.id}
      rowClass={(c) => (openId === c.id ? 'open' : c.column === 'done' ? 'tk-tdone' : '')}
      state={state}
      onRetry={onRetry}
      empty={{ title: t('tasks.page.empty') }}
      toolbar={toolbar}
      defaultSort={{ id: 'status', dir: 'asc' }}
      bulk={(picked, clear) => (
        <>
          <button
            type="button"
            className="secondary"
            onClick={() => {
              onDoneMany(picked.filter((c) => c.column !== 'done'));
              clear();
            }}
          >
            <CircleCheck aria-hidden="true" />
            {t('tasks.table.markDone')}
          </button>
          <button
            type="button"
            className="btn-danger"
            onClick={() => onDeleteMany([...picked], clear)}
          >
            {t('tasks.table.delete')}
          </button>
        </>
      )}
    />
  );
}
