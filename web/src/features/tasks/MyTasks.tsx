// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Của tôi" on the Nhiệm vụ page (round 10): filter chips with counts (B1), project and label
// filters, Bảng / Danh sách / Lịch (B2, E5), the four columns Để sau, Cần làm, Đang làm, Xong
// (C1) with drag and drop or Alt+arrow keys, the card drawer (C6) and "Hoàn tác" (K1).
import { Plus } from 'lucide-react';
import { type DragEvent, type FormEvent, type KeyboardEvent, useCallback, useEffect, useMemo, useReducer, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';

import { ApiError } from '../../api';
import { currentOptions } from '../../ui/datetime';
import { useDisplay } from '../../ui/display';
import { matchesProject, ProjectFilter, useProjectNames } from '../projects/labels';
import {
  type Board,
  type Card,
  COLUMNS,
  type ColumnId,
  createCard,
  deleteCard,
  doneCards,
  getBoard,
  getCard,
  type Job,
  listJobs,
  moveCard,
  rescheduleOverdue,
  restoreDue,
} from './api';
import { CardDrawer } from './CardDrawer';
import { CardFace } from './CardFace';
import { allDayIso, dayKey, type Filter, FILTERS, matchesFilter, zoneOrDevice } from './dates';
import { jobErrorMessage } from './errors';
import { TasksCalendar } from './TasksCalendar';
import { type Undo } from './UndoToasts';

const EMPTY: Board = { backlog: [], todo: [], doing: [], done: [] };
export type View = 'board' | 'list' | 'calendar';
const VIEW_KEY = 'eve.tasks.view';
const PHONE = '(max-width: 700px)';

/** The saved view, else Bảng on a computer and Danh sách on a phone (round 10, B2). */
export function initialView(): View {
  try {
    const saved = window.localStorage.getItem(VIEW_KEY);
    if (saved === 'board' || saved === 'list' || saved === 'calendar') return saved;
  } catch {
    /* storage can be off */
  }
  return typeof window.matchMedia === 'function' && window.matchMedia(PHONE).matches ? 'list' : 'board';
}

function saveView(view: View) {
  try {
    window.localStorage.setItem(VIEW_KEY, view);
  } catch {
    /* storage can be off */
  }
}

function useNow(): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 60_000);
    return () => window.clearInterval(id);
  }, []);
  return now;
}

interface Props {
  projectId?: string;
  undo: Undo;
  /** In a project's side panel there is no room for the four columns. */
  compact?: boolean;
  /** Go to the "Eve làm" tab (a run picked on the calendar). */
  onShowEve: () => void;
}

export function MyTasks({ projectId, undo, compact = false, onShowEve }: Props) {
  const { t } = useTranslation();
  const display = useDisplay();
  const timeZone = zoneOrDevice(currentOptions().timeZone);
  void display; // re-render when Settings > Hiển thị changes
  const now = useNow();
  const projects = useProjectNames(true);
  const [params, setParams] = useSearchParams();
  const [board, setBoard] = useState<Board>(EMPTY);
  const [older, setOlder] = useState<Card[]>([]);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  // "Quá hạn" on the Overview opens the page on that chip: /tasks?filter=overdue.
  const [filter, setFilter] = useState<Filter>(() => {
    const asked = params.get('filter');
    return (FILTERS as readonly string[]).includes(asked ?? '') ? (asked as Filter) : 'all';
  });
  const [project, setProject] = useState('');
  const [label, setLabel] = useState('');
  const [chosen, setView] = useState<View>(initialView);
  const view: View = compact && chosen === 'board' ? 'list' : chosen;
  const [draft, setDraft] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [dragged, setDragged] = useState<string | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [version, reload] = useReducer((n: number) => n + 1, 0);
  const openId = params.get('card');

  useEffect(() => {
    let active = true;
    Promise.all([getBoard(projectId), doneCards(projectId).catch(() => [])])
      .then(([data, done]) => {
        if (!active) return;
        setBoard({ ...EMPTY, ...data });
        setOlder(done);
        setLoadFailed(false);
      })
      .catch(() => {
        if (active) setLoadFailed(true);
      });
    return () => {
      active = false;
    };
  }, [version, projectId]);

  // The calendar also shows Eve's runs ahead (round 10, E5).
  useEffect(() => {
    if (view !== 'calendar') return undefined;
    let active = true;
    listJobs(projectId)
      .then((list) => {
        if (active) setJobs(list);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [view, projectId, version]);

  const open = useCallback(
    (id: string | null) => {
      const next = new URLSearchParams(params);
      if (id) next.set('card', id);
      else next.delete('card');
      setParams(next, { replace: !id });
    },
    [params, setParams],
  );

  const visible = useCallback(
    (card: Card) =>
      !hidden.has(card.id) &&
      (projectId || matchesProject(card.project_id, project)) &&
      (!label || card.labels.includes(label)),
    [hidden, projectId, project, label],
  );

  const all = useMemo(() => COLUMNS.flatMap((c) => board[c]).filter(visible), [board, visible]);
  const doneAll = useMemo(() => {
    const seen = new Set(board.done.map((c) => c.id));
    return [...board.done, ...older.filter((c) => !seen.has(c.id))].filter(visible);
  }, [board.done, older, visible]);
  const counts = useMemo(() => {
    const out = {} as Record<Filter, number>;
    for (const f of FILTERS) out[f] = f === 'done' ? doneAll.length : all.filter((c) => matchesFilter(c, f, now, timeZone)).length;
    return out;
  }, [all, doneAll, now, timeZone]);
  const labels = useMemo(() => [...new Set(COLUMNS.flatMap((c) => board[c]).flatMap((c) => c.labels))].sort(), [board]);

  const shownIn = (column: ColumnId): Card[] => {
    if (filter === 'done') return column === 'done' ? doneAll : [];
    return board[column].filter((c) => visible(c) && matchesFilter(c, filter, now, timeZone));
  };

  function changed(card: Card) {
    setBoard((b) => {
      const next = { ...b } as Board;
      for (const c of COLUMNS) next[c] = b[c].filter((x) => x.id !== card.id);
      const list = [...next[card.column], card].sort((a, z) => a.position - z.position);
      next[card.column] = list;
      return next;
    });
  }

  async function move(card: Card, column: ColumnId, index: number) {
    const from = card.column;
    const fromIndex = board[from].findIndex((c) => c.id === card.id);
    try {
      const moved = await moveCard(card.id, card.version, column, index);
      setError(null);
      reload();
      if (column !== from) announceMove(moved, from, fromIndex);
    } catch (err) {
      setError(jobErrorMessage(err, t));
      reload();
    }
  }

  function announceMove(moved: Card, from: ColumnId, fromIndex: number) {
    undo.push({
      text:
        moved.column === 'done'
          ? t('tasks.undo.done', { title: moved.title })
          : t('tasks.undo.moved', { title: moved.title, column: t(`tasks.kanban.columns.${moved.column}`) }),
      undo: async () => {
        await moveCard(moved.id, moved.version, from, Math.max(0, fromIndex));
        reload();
      },
    });
  }

  function remove(card: Card) {
    setHidden((h) => new Set(h).add(card.id));
    if (openId === card.id) open(null);
    undo.push({
      text: t('tasks.undo.deleted', { title: card.title }),
      undo: () =>
        setHidden((h) => {
          const next = new Set(h);
          next.delete(card.id);
          return next;
        }),
      commit: async () => {
        // The drawer may have saved since: delete the card as it is now.
        try {
          const latest = await getCard(card.id);
          await deleteCard(card.id, latest.version);
        } catch (err) {
          if (!(err instanceof ApiError && err.status === 404)) throw err;
        }
        reload();
      },
    });
  }

  async function add(event: FormEvent) {
    event.preventDefault();
    const title = draft.trim();
    if (!title) return;
    setDraft('');
    try {
      const today = dayKey(new Date(), timeZone);
      // A task added while "Hôm nay" is chosen is due today, so it stays in sight.
      const due = filter === 'today' ? { due_at: allDayIso(today), due_all_day: true } : {};
      await createCard({ title, ...(projectId ? { project_id: projectId } : {}), ...due });
      setError(null);
    } catch (err) {
      setError(jobErrorMessage(err, t));
    }
    reload();
  }

  async function moveAllToday() {
    try {
      const moved = await rescheduleOverdue(projectId);
      reload();
      if (moved.length)
        undo.push({
          text: t('tasks.page.movedToday', { count: moved.length }),
          undo: async () => {
            await restoreDue(moved);
            reload();
          },
        });
    } catch (err) {
      setError(jobErrorMessage(err, t));
    }
  }

  function drop(event: DragEvent, column: ColumnId, before?: Card) {
    event.preventDefault();
    event.stopPropagation();
    const card = all.find((c) => c.id === dragged) ?? doneAll.find((c) => c.id === dragged);
    setDragged(null);
    if (!card) return;
    const list = board[column].filter((c) => c.id !== card.id);
    const index = before ? Math.max(0, list.findIndex((c) => c.id === before.id)) : list.length;
    void move(card, column, index);
  }

  const keyMove = (card: Card) => (event: KeyboardEvent<HTMLButtonElement>) => {
    if (!event.altKey) return;
    const col = COLUMNS.indexOf(card.column);
    const list = board[card.column];
    const at = list.findIndex((c) => c.id === card.id);
    if (event.key === 'ArrowLeft' && col > 0) void move(card, COLUMNS[col - 1] as ColumnId, 10000);
    else if (event.key === 'ArrowRight' && col < COLUMNS.length - 1) void move(card, COLUMNS[col + 1] as ColumnId, 10000);
    else if (event.key === 'ArrowUp' && at > 0) void move(card, card.column, at - 1);
    else if (event.key === 'ArrowDown' && at < list.length - 1) void move(card, card.column, at + 1);
    else return;
    event.preventDefault();
  };

  function tick(card: Card, done: boolean) {
    void move(card, done ? 'done' : 'todo', 10000);
  }

  const face = (card: Card) => (
    <CardFace
      card={card}
      now={now}
      timeZone={timeZone}
      project={!projectId && !project && card.project_id ? projects.get(card.project_id) : undefined}
      onOpen={() => open(card.id)}
      onKey={keyMove(card)}
    />
  );

  const chooseView = (next: View) => {
    setView(next);
    saveView(next);
  };

  return (
    <div className={openId ? 'tk-mine tk-with-drawer' : 'tk-mine'}>
      <div className="tk-main">
        <div className="tk-filters" role="group" aria-label={t('tasks.filters.label')}>
          {FILTERS.map((f) => (
            <button key={f} type="button" className="tk-chip" aria-pressed={filter === f} onClick={() => setFilter(f)}>
              {t(`tasks.filters.${f}`)} <span className="tk-count">{counts[f]}</span>
            </button>
          ))}
        </div>
        <div className="tk-toolbar">
          {!projectId && <ProjectFilter projects={projects} value={project} onChange={setProject} />}
          {labels.length > 0 && (
            <label className="proj-filter">
              <span>{t('tasks.page.label')}</span>
              <select value={label} onChange={(e) => setLabel(e.target.value)}>
                <option value="">{t('tasks.page.allLabels')}</option>
                {labels.map((l) => (
                  <option key={l} value={l}>
                    {l}
                  </option>
                ))}
              </select>
            </label>
          )}
          {filter === 'overdue' && counts.overdue > 0 && (
            <button type="button" className="tk-chip" onClick={() => void moveAllToday()}>
              {t('tasks.page.moveAllToday')}
            </button>
          )}
          <span className="spacer" />
          <div className="tk-seg" role="group" aria-label={t('tasks.page.viewLabel')}>
            {(compact ? (['list', 'calendar'] as const) : (['board', 'list', 'calendar'] as const)).map((v) => (
              <button key={v} type="button" aria-pressed={view === v} onClick={() => chooseView(v)}>
                {t(`tasks.page.views.${v}`)}
              </button>
            ))}
          </div>
        </div>
        <form onSubmit={(e) => void add(e)} className="tk-new">
          <input
            aria-label={t('tasks.page.newCard')}
            placeholder={t('tasks.page.newCard')}
            value={draft}
            maxLength={300}
            onChange={(e) => setDraft(e.target.value)}
          />
          <button type="submit" className="tk-btn">
            <Plus aria-hidden="true" />
            {t('tasks.page.add')}
          </button>
        </form>
        {loadFailed && <p className="error">{t('tasks.page.loadFailed')}</p>}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <p id="tk-drag-hint" className="visually-hidden">
          {t('tasks.card.dragHint')}
        </p>

        {view === 'board' && (
          <div className="tk-board">
            {COLUMNS.map((column) => {
              const cards = shownIn(column);
              return (
                <section
                  key={column}
                  className="tk-col"
                  data-testid={`col-${column}`}
                  aria-label={t(`tasks.kanban.columns.${column}`)}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={(e) => drop(e, column)}
                >
                  <h3>
                    {t(`tasks.kanban.columns.${column}`)} <span className="tk-count">{cards.length}</span>
                  </h3>
                  <ul>
                    {cards.map((card) => (
                      <li
                        key={card.id}
                        className={`tk-card prio-${card.priority}${openId === card.id ? ' open' : ''}`}
                        draggable
                        onDragStart={() => setDragged(card.id)}
                        onDragEnd={() => setDragged(null)}
                        onDragOver={(e) => e.preventDefault()}
                        onDrop={(e) => drop(e, column, card)}
                      >
                        {face(card)}
                      </li>
                    ))}
                  </ul>
                  {column === 'done' && filter !== 'done' && <p className="tk-hint">{t('tasks.page.doneOlder')}</p>}
                </section>
              );
            })}
          </div>
        )}

        {view === 'list' && (
          <div className="tk-list">
            {COLUMNS.map((column) => {
              const cards = shownIn(column);
              if (cards.length === 0) return null;
              return (
                <section key={column} aria-label={t(`tasks.kanban.columns.${column}`)}>
                  <h3>
                    {t(`tasks.kanban.columns.${column}`)} <span className="tk-count">{cards.length}</span>
                  </h3>
                  <ul>
                    {cards.map((card) => (
                      <li key={card.id} className={`tk-row prio-${card.priority}${openId === card.id ? ' open' : ''}`}>
                        <input
                          type="checkbox"
                          checked={card.column === 'done'}
                          aria-label={card.title}
                          onChange={(e) => tick(card, e.target.checked)}
                        />
                        <div className="tk-row-body">{face(card)}</div>
                      </li>
                    ))}
                  </ul>
                </section>
              );
            })}
            {COLUMNS.every((c) => shownIn(c).length === 0) && <p className="tk-hint">{t('tasks.page.empty')}</p>}
          </div>
        )}

        {view === 'calendar' && (
          <TasksCalendar
            cards={all.filter((c) => matchesFilter(c, filter, now, timeZone))}
            jobs={jobs}
            now={now}
            timeZone={timeZone}
            onOpenCard={open}
            onOpenJob={onShowEve}
            renderCard={face}
          />
        )}
      </div>
      {openId && (
        <CardDrawer
          key={openId}
          cardId={openId}
          timeZone={timeZone}
          projects={projects}
          inProject={Boolean(projectId)}
          onChanged={changed}
          onMoved={(card, from, fromIndex) => {
            reload();
            announceMove(card, from, fromIndex);
          }}
          onDelete={remove}
          onClose={() => {
            open(null);
            reload();
          }}
        />
      )}
    </div>
  );
}
