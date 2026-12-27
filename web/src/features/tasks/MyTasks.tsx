// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Của tôi" on the Nhiệm vụ page (round 10): filter chips with counts (B1), project and label
// filters, Bảng / Danh sách / Lịch (B2, E5), the four columns Để sau, Cần làm, Đang làm, Xong
// (C1) with drag and drop or Alt+arrow keys, the card drawer (C6) and "Hoàn tác" (K1).
import '../projects/projects.css';
import {
  Archive,
  CalendarClock,
  CalendarDays,
  CalendarRange,
  Circle,
  CircleCheck,
  CircleDot,
  Clock,
  Folder,
  Inbox,
  List,
  type LucideIcon,
  Plus,
  Sun,
  Trash2,
} from 'lucide-react';
import { type DragEvent, type FormEvent, type KeyboardEvent, type ReactNode, useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';

import { ApiError } from '../../api';
import { currentOptions } from '../../ui/datetime';
import { FieldError, focusFirstInvalid, invalidProps } from '../../ui/FieldError';
import { confirm } from '../../ui/confirm';
import { BarButton, PhoneHead } from '../../shell/phone/PhoneBar';
import { useDisplay } from '../../ui/display';
import { PhoneAdd, PhoneChips, PhoneItem, PhonePickChip, PhoneTile } from '../../ui/phoneKit';
import type { SheetEntry } from '../../ui/Sheet';
import { useKept, useKeptNote } from '../../ui/useKept';
import { fold } from '../../notes/search';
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
import { useCardNames } from './cardPeople';
import { allDayIso, dayKey, type Filter, FILTERS, matchesFilter, zoneOrDevice } from './dates';
import { jobErrorMessage } from './errors';
import { TaskRow } from './phone';
import { TaskTable } from './TaskTable';
import { TasksCalendar } from './TasksCalendar';
import { inNote, type Undo } from './UndoToasts';
import './i18n';

const EMPTY: Board = { backlog: [], todo: [], doing: [], done: [] };
export type View = 'board' | 'list' | 'calendar';
const VIEW_KEY = 'eve.tasks.view';
const PHONE = '(max-width: 720px)';

/** The lists on the phone's first screen (04/12, like ma_nguon-mau): icon and colour of each. */
const PHONE_LISTS: Record<Filter, [LucideIcon, string]> = {
  all: [List, 'teal'],
  today: [Sun, 'warn'],
  upcoming: [CalendarRange, 'cat-7'],
  overdue: [Clock, 'err'],
  nodate: [Inbox, 'muted'],
  done: [CircleCheck, 'ok'],
};
const COLUMN_ICONS: Record<ColumnId, LucideIcon> = { backlog: Archive, todo: Circle, doing: CircleDot, done: CircleCheck };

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
  /** A phone: lists first, one list at a time (04/12); in a project the lists are one strip of chips. */
  phone?: boolean;
  /** Phone: "Của tôi" and "Eve làm", drawn under the bar of the first screen. */
  tabs?: ReactNode;
}

export function MyTasks({ projectId, undo, compact = false, onShowEve, phone = false, tabs }: Props) {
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
  const [chosenFilter, setFilter] = useState<Filter>(() => {
    const asked = params.get('filter');
    return (FILTERS as readonly string[]).includes(asked ?? '') ? (asked as Filter) : 'all';
  });
  const [chosenProject, setProject] = useState('');
  const [label, setLabel] = useState('');
  const [chosen, setView] = useState<View>(initialView);
  // On a phone the list comes from the address: ?list=today, ?list=calendar, ?list=proj:<id>;
  // "Quá hạn" on the Overview (?filter=overdue) opens that list.
  const paged = phone && !compact;
  const phoneList = paged ? (params.get('list') ?? params.get('filter')) : null;
  const phoneFilter = (FILTERS as readonly string[]).includes(phoneList ?? '') ? (phoneList as Filter) : 'all';
  const phoneProject = phoneList?.startsWith('proj:') ? phoneList.slice(5) : '';
  const filter: Filter = paged ? phoneFilter : chosenFilter;
  const project = paged ? phoneProject : chosenProject;
  const view: View = paged ? (phoneList === 'calendar' ? 'calendar' : 'list') : compact && chosen === 'board' ? 'list' : chosen;
  const [draft, setDraft] = useKept(`task.new.${projectId ?? ''}`, '');
  const [query, setQuery] = useState('');
  // "Thêm" with an empty box says so under the box (UI-044) instead of doing nothing.
  const [draftError, setDraftError] = useKeptNote<string | null>(`task.new.${projectId ?? ''}.draftError`, null);
  const [error, setError] = useKeptNote<string | null>(`task.new.${projectId ?? ''}.error`, null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [loaded, setLoaded] = useState(false);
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
        setLoaded(true);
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
  const named = useCardNames([...all, ...doneAll]);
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
          ? t('tasks.undo.done', { title: inNote(moved.title) })
          : t('tasks.undo.moved', { title: inNote(moved.title), column: t(`tasks.kanban.columns.${moved.column}`) }),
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
      text: t('tasks.undo.deleted', { title: inNote(card.title) }),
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

  /** "Xoá" on several ticked rows: one question, then one "Hoàn tác" for the whole batch
   * (QA3-002: one note per card pushed all but the last three out of reach). */
  async function removeMany(cards: Card[], done: () => void) {
    const [only] = cards;
    if (!only) return;
    if (cards.length === 1) {
      done();
      remove(only);
      return;
    }
    const ok = await confirm({
      body: t('tasks.table.confirmDelete', { count: cards.length }),
      confirmLabel: t('tasks.table.delete'),
      tone: 'danger',
    });
    if (!ok) return;
    done();
    const ids = cards.map((c) => c.id);
    setHidden((h) => new Set([...h, ...ids]));
    if (openId && ids.includes(openId)) open(null);
    undo.push({
      text: t('tasks.undo.deletedMany', { count: cards.length }),
      undo: () =>
        setHidden((h) => {
          const next = new Set(h);
          for (const id of ids) next.delete(id);
          return next;
        }),
      commit: async () => {
        // Together, not one after another: the page may be closing.
        const results = await Promise.allSettled(
          ids.map(async (id) => {
            try {
              const latest = await getCard(id);
              await deleteCard(id, latest.version);
            } catch (err) {
              if (!(err instanceof ApiError && err.status === 404)) throw err;
            }
          }),
        );
        reload();
        const failed = results.find((r) => r.status === 'rejected');
        if (failed) {
          // What could not be deleted comes back into view.
          setHidden((h) => {
            const next = new Set(h);
            for (const id of ids) next.delete(id);
            return next;
          });
          throw failed.reason;
        }
      },
    });
  }

  async function add(event: FormEvent) {
    event.preventDefault();
    const title = draft.trim();
    if (!title) {
      setDraftError(t('common.form.required', { field: t('tasks.form.title') }));
      focusFirstInvalid(event.currentTarget as HTMLFormElement);
      return;
    }
    setDraftError(null);
    setDraft('');
    await addCard(title);
  }

  async function addCard(title: string) {
    try {
      const today = dayKey(new Date(), timeZone);
      // A task added while "Hôm nay" is chosen is due today, so it stays in sight.
      const due = filter === 'today' ? { due_at: allDayIso(today), due_all_day: true } : {};
      const into = projectId ?? (project && project !== 'none' ? project : undefined);
      await createCard({ title, ...(into ? { project_id: into } : {}), ...due });
      setError(null);
    } catch (err) {
      setError(jobErrorMessage(err, t));
      // Not taken: the text goes back into its box, unless the next one is being typed there.
      setDraft((now) => now || title);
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

  // The cards are drawn again only when they change, not with every key in "Thêm việc…".
  const act = useRef({ open, keyMove });
  useEffect(() => {
    act.current = { open, keyMove };
  });
  const openCard = useCallback((card: Card) => act.current.open(card.id), []);
  const cardKey = useCallback((card: Card, event: KeyboardEvent<HTMLButtonElement>) => act.current.keyMove(card)(event), []);

  function tick(card: Card, done: boolean) {
    void move(card, done ? 'done' : 'todo', 10000);
  }

  /** "Đánh dấu xong" on several ticked rows: one note, one "Hoàn tác" for the whole batch (QA3-005). */
  async function doneMany(cards: Card[]) {
    const [only] = cards;
    if (!only) return;
    if (cards.length === 1) {
      tick(only, true);
      return;
    }
    const moved: { card: Card; from: ColumnId; index: number }[] = [];
    let failed: unknown = null;
    for (const card of cards) {
      const index = board[card.column].findIndex((c) => c.id === card.id);
      try {
        moved.push({ card: await moveCard(card.id, card.version, 'done', 10000), from: card.column, index });
      } catch (err) {
        failed ??= err;
      }
    }
    setError(failed === null ? null : jobErrorMessage(failed, t));
    reload();
    if (moved.length === 0) return;
    undo.push({
      text: t('tasks.undo.doneMany', { count: moved.length }),
      undo: async () => {
        try {
          // The lowest place first, so each card finds the ones above it where they were.
          for (const { card, from, index } of [...moved].sort((a, z) => a.index - z.index)) {
            await moveCard(card.id, card.version, from, Math.max(0, index));
          }
        } finally {
          reload();
        }
      },
    });
  }

  const face = (card: Card) => (
    <CardFace
      card={named(card)}
      now={now}
      timeZone={timeZone}
      project={!projectId && !project && card.project_id ? projects.get(card.project_id) : undefined}
      onOpen={openCard}
      onKey={cardKey}
    />
  );

  const chooseView = (next: View) => {
    setView(next);
    saveView(next);
  };

  // Computers and tablets get the shared table; a phone and the small panel of a project keep the rows.
  const table = view === 'list' && !compact;
  const goList = (list: string | null) => {
    const next = new URLSearchParams(params);
    next.delete('filter');
    next.delete('card');
    if (list) next.set('list', list);
    else next.delete('list');
    setParams(next);
  };
  const phoneTitle =
    phoneList === 'calendar'
      ? t('tasks.page.views.calendar')
      : phoneProject
        ? (projects.get(phoneProject)?.name ?? t('tasks.phone.projects'))
        : t(`tasks.filters.${filter}`);
  // Open cards per project, for the "Dự án" rows (only on the page of all tasks).
  const openByProject = useMemo(() => {
    const out = new Map<string, number>();
    for (const c of COLUMNS.filter((col) => col !== 'done').flatMap((col) => board[col])) {
      if (c.project_id && !hidden.has(c.id)) out.set(c.project_id, (out.get(c.project_id) ?? 0) + 1);
    }
    return out;
  }, [board, hidden]);
  const shownProjects = [...projects.values()].filter((p) => !p.archived && !p.deleted_at);

  const drawer = openId && (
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
  );

  if (phone) {
    // One card at a time takes the whole screen, with a bar of its own.
    if (openId) return drawer;
    const menuOf = (card: Card): SheetEntry[] => [
      ...COLUMNS.filter((c) => c !== card.column).map((c) => ({
        icon: COLUMN_ICONS[c],
        label: t('tasks.phone.moveTo', { column: t(`tasks.kanban.columns.${c}`) }),
        onSelect: () => void move(card, c, 10000),
      })),
      '-',
      { icon: Trash2, label: t('tasks.drawer.delete'), danger: true, onSelect: () => remove(card) },
    ];
    const taskRow = (card: Card) => (
      <TaskRow
        key={card.id}
        card={named(card)}
        now={now}
        timeZone={timeZone}
        project={!projectId && !project && card.project_id ? projects.get(card.project_id)?.name : undefined}
        menu={menuOf(card)}
        onOpen={() => open(card.id)}
        onTick={(done) => tick(card, done)}
      />
    );
    const problems = (
      <>
        {loadFailed && <p className="error">{t('tasks.page.loadFailed')}</p>}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </>
    );
    const addRow = <PhoneAdd label={t('tasks.page.newCard')} max={300} text={draft} onText={setDraft} onAdd={(title) => void addCard(title)} />;
    const calendar = (
      <TasksCalendar
        cards={all.filter((c) => matchesFilter(c, filter, now, timeZone))}
        jobs={jobs}
        now={now}
        timeZone={timeZone}
        onOpenCard={open}
        onOpenJob={onShowEve}
        renderCard={taskRow}
        phone
      />
    );
    const groups = COLUMNS.map((column) => ({ column, cards: shownIn(column) })).filter((g) => g.cards.length > 0);
    const list = (
      <>
        {groups.map(({ column, cards }) => (
          <section key={column} aria-label={t(`tasks.kanban.columns.${column}`)}>
            {(groups.length > 1 || filter === 'all') && (
              <h2 className="ph-h">
                {t(`tasks.kanban.columns.${column}`)} <span>{cards.length}</span>
              </h2>
            )}
            <ul className="ph-list">{cards.map(taskRow)}</ul>
          </section>
        ))}
        {groups.length === 0 && <p className="ph-empty">{loaded || loadFailed ? t('tasks.page.empty') : t('common.loading')}</p>}
      </>
    );
    const labelChip = labels.length > 0 && (
      <PhonePickChip
        label={t('tasks.page.label')}
        value={label}
        plain=""
        onChange={setLabel}
        options={[{ value: '', label: t('tasks.page.allLabels') }, ...labels.map((l) => ({ value: l, label: l }))]}
      />
    );
    const today = filter === 'overdue' && counts.overdue > 0 && (
      <button type="button" className="ph-chip" onClick={() => void moveAllToday()}>
        <CalendarClock aria-hidden="true" />
        {t('tasks.page.moveAllToday')}
      </button>
    );

    if (compact) {
      return (
        <>
          {tabs}
          <PhoneChips<Filter>
            label={t('tasks.filters.label')}
            value={filter}
            onChange={setFilter}
            chips={FILTERS.map((f) => ({ id: f, label: t(`tasks.filters.${f}`), count: counts[f] }))}
            end={
              <BarButton
                icon={view === 'calendar' ? List : CalendarDays}
                className="quiet"
                label={t(`tasks.page.views.${view === 'calendar' ? 'list' : 'calendar'}`)}
                onClick={() => chooseView(view === 'calendar' ? 'list' : 'calendar')}
              />
            }
          />
          {(labelChip || today) && (
            <div className="ph-row">
              {labelChip}
              {today}
            </div>
          )}
          {addRow}
          {problems}
          {view === 'calendar' ? calendar : list}
        </>
      );
    }

    if (!phoneList) {
      const wanted = fold(query.trim());
      const found = wanted
        ? [...all.filter((c) => c.column !== 'done'), ...doneAll].filter((c) =>
            fold(`${c.title} ${c.description} ${c.labels.join(' ')}`).includes(wanted),
          )
        : [];
      return (
        <>
          <PhoneHead search={{ value: query, onChange: setQuery, label: t('tasks.phone.search') }} />
          {wanted ? (
            found.length > 0 ? (
              <ul className="ph-list" aria-label={t('tasks.phone.search')}>
                {found.map(taskRow)}
              </ul>
            ) : (
              <p className="ph-empty">{t('tasks.phone.noMatch')}</p>
            )
          ) : (
            <>
              {tabs}
              {addRow}
              {problems}
              <nav className="ph-tiles" aria-label={t('tasks.phone.lists')}>
                {FILTERS.map((f) => (
                  <PhoneTile
                    key={f}
                    icon={PHONE_LISTS[f][0]}
                    tone={PHONE_LISTS[f][1]}
                    label={t(`tasks.filters.${f}`)}
                    value={counts[f]}
                    onOpen={() => goList(f)}
                  />
                ))}
                <PhoneTile icon={CalendarDays} label={t('tasks.page.views.calendar')} onOpen={() => goList('calendar')} />
              </nav>
              {!projectId && shownProjects.length > 0 && (
                <>
                  <h2 className="ph-h">{t('tasks.phone.projects')}</h2>
                  <ul className="ph-list">
                    {shownProjects.map((p) => (
                      <PhoneItem
                        key={p.id}
                        icon={Folder}
                        title={p.name}
                        right={openByProject.get(p.id) ? <span className="ph-val">{openByProject.get(p.id)}</span> : undefined}
                        go
                        onOpen={() => goList(`proj:${p.id}`)}
                      />
                    ))}
                  </ul>
                </>
              )}
            </>
          )}
        </>
      );
    }

    return (
      <>
        <PhoneHead title={phoneTitle} back={{ label: t('tasks.phone.back'), onClick: () => goList(null) }} />
        {view === 'calendar' ? (
          <>
            {problems}
            {calendar}
          </>
        ) : (
          <>
            {(labelChip || today) && (
              <div className="ph-row">
                {labelChip}
                {today}
              </div>
            )}
            {filter !== 'done' && <div className="tk-ph-add">{addRow}</div>}
            {problems}
            {list}
          </>
        )}
      </>
    );
  }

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
        <form onSubmit={(e) => void add(e)} className="tk-new" noValidate>
          <input
            aria-label={t('tasks.page.newCard')}
            placeholder={t('tasks.page.newCard')}
            value={draft}
            maxLength={300}
            aria-required="true"
            {...invalidProps('tk-new-error', draftError)}
            onChange={(e) => {
              setDraft(e.target.value);
              if (draftError && e.target.value.trim()) setDraftError(null);
            }}
          />
          <button type="submit" className="tk-btn">
            <Plus aria-hidden="true" />
            {t('tasks.page.add')}
          </button>
          <FieldError id="tk-new-error" text={draftError} />
        </form>
        {loadFailed && !table && <p className="error">{t('tasks.page.loadFailed')}</p>}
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
                  <h2>
                    {t(`tasks.kanban.columns.${column}`)} <span className="tk-count">{cards.length}</span>
                  </h2>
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

        {table && (
          <TaskTable
            cards={(filter === 'done' ? doneAll : COLUMNS.flatMap((c) => shownIn(c))).map(named)}
            now={now}
            timeZone={timeZone}
            projects={projects}
            oneProject={Boolean(projectId) || project !== ''}
            openId={openId}
            state={loadFailed ? 'error' : loaded ? 'ready' : 'loading'}
            onRetry={reload}
            onOpen={open}
            onKey={keyMove}
            onTick={tick}
            onDoneMany={(picked) => void doneMany(picked)}
            onDeleteMany={(picked, done) => void removeMany(picked, done)}
          />
        )}

        {view === 'list' && compact && (
          <div className="tk-list">
            {COLUMNS.map((column) => {
              const cards = shownIn(column);
              if (cards.length === 0) return null;
              return (
                <section key={column} aria-label={t(`tasks.kanban.columns.${column}`)}>
                  <h2>
                    {t(`tasks.kanban.columns.${column}`)} <span className="tk-count">{cards.length}</span>
                  </h2>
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
      {drawer}
    </div>
  );
}
