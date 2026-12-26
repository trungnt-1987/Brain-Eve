// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Eve làm" on the Nhiệm vụ page (round 10): Lời nhắc, Việc định kỳ, the system's own
// background work (view only) and the runs that failed in the last 7 days (E1); each job has
// Chạy ngay, Tạm dừng / Bật lại, Bỏ qua lần tới, Sửa, Nhân bản, Xoá with "Hoàn tác", and Dừng
// while it runs (E3); Danh sách or Lịch (E5).
import {
  Bell,
  CalendarDays,
  CirclePlay,
  Copy,
  Cpu,
  DatabaseBackup,
  MessagesSquare,
  MoreHorizontal,
  Pencil,
  Plus,
  Repeat,
  SkipForward,
  Sparkles,
  Square,
  SquareKanban,
  Trash2,
  TriangleExclamationPoint,
} from 'lucide-react';
import { type ReactNode, useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useSearchParams } from 'react-router';

import { getStatus, type LearningStatus } from '../../learningApi';
import { currentOptions, formatDateTime } from '../../ui/datetime';
import { useDisplay } from '../../ui/display';
import { BarButton, PageNote, PhoneHead } from '../../shell/phone/PhoneBar';
import { PhoneChips, PhoneItem, PhoneSwitch, PhoneTile, PhoneWarn } from '../../ui/phoneKit';
import type { SheetEntry } from '../../ui/Sheet';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePoll } from '../../ui/usePoll';
import { type BackupStatus, getBackup } from '../backup/api';
import { type ChannelInfo, listChannels, namedChannels } from '../channels/api';
import { matchesProject, ProjectFilter, ProjectLabel, useProjectNames } from '../projects/labels';
import {
  type Card,
  deleteJob,
  duplicateJob,
  failedRuns,
  getBoard,
  type Job,
  type JobRun,
  type JobsMeta,
  jobsMeta,
  listJobs,
  patchJob,
  runJob,
  skipJob,
  stopJob,
  unskipJob,
} from './api';
import { CardFace } from './CardFace';
import { useCardNames } from './cardPeople';
import { clockText, zoneOrDevice } from './dates';
import { jobErrorMessage } from './errors';
import { JobDrawer } from './JobDrawer';
import { describeJob } from './schedule';
import { TaskRow } from './phone';
import { TasksCalendar } from './TasksCalendar';
import { inNote, type Undo } from './UndoToasts';

const VIEW_KEY = 'eve.tasks.eveView';
const POLL_MS = 10_000;
/** A timer longer than this is not needed: a change made elsewhere shows by then too. */
const LONGEST_MS = 60 * 60_000;
/** The server starts a job within a moment of its time; one later than this is not waited for. */
const OVERDUE_MS = 60_000;

/** How long until the list says something else because the next job has run (RQA3-04); null: none is due. */
function untilNextRun(jobs: Job[], now: number): number | null {
  const times = jobs
    .filter((j) => j.enabled && j.next_run_at !== null)
    .map((j) => new Date(j.next_run_at as string).getTime() - now)
    .filter((ms) => ms > -OVERDUE_MS);
  return times.length ? Math.min(Math.max(Math.min(...times) + 2000, POLL_MS), LONGEST_MS) : null;
}

function readView(): 'list' | 'calendar' {
  try {
    return window.localStorage.getItem(VIEW_KEY) === 'calendar' ? 'calendar' : 'list';
  } catch {
    return 'list';
  }
}

interface Props {
  projectId?: string;
  undo: Undo;
  /** Open a card on the "Của tôi" tab. */
  onOpenCard: (id: string) => void;
  /** A phone: the parts first, one part at a time (04/12); in a project they are one strip of chips. */
  phone?: boolean;
  compact?: boolean;
  /** Phone: "Của tôi" and "Eve làm", drawn under the bar of the first screen. */
  tabs?: ReactNode;
}

type Part = 'rem' | 'rec' | 'err' | 'sys' | 'calendar';
const PARTS: readonly Part[] = ['rem', 'rec', 'err', 'sys', 'calendar'];

type Editing = { job: Job | null } | null;

export function EveTab({ projectId, undo, onOpenCard, phone = false, compact = false, tabs }: Props) {
  const { t } = useTranslation();
  useDisplay();
  const timeZone = zoneOrDevice(currentOptions().timeZone);
  const projects = useProjectNames(!projectId);
  const [filter, setFilter] = useState('');
  const [jobs, setJobs] = useState<Job[]>([]);
  const [meta, setMeta] = useState<JobsMeta | null>(null);
  const [failed, setFailed] = useState<JobRun[]>([]);
  const [learning, setLearning] = useState<LearningStatus | null>(null);
  const [readChannels, setChannels] = useState<ChannelInfo[] | null>(null);
  const channels = useMemo(() => (readChannels ? namedChannels(readChannels, t) : null), [readChannels, t]);
  const [backup, setBackup] = useState<BackupStatus | 'error' | null>(null);
  const [cards, setCards] = useState<Card[]>([]);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [error, setError] = useKeptNote<string | null>(`job.editing.${projectId ?? ''}.error`, null);
  const [editing, setEditing] = useKept<Editing>(`job.editing.${projectId ?? ''}`, null);
  const [menu, setMenu] = useState<string | null>(null);
  const [view, setView] = useState<'list' | 'calendar'>(readView);
  const [version, reload] = useReducer((n: number) => n + 1, 0);
  const now = useMemo(() => new Date(), [version]); // eslint-disable-line react-hooks/exhaustive-deps
  // A notice about a job opens its drawer and run history: /tasks?tab=eve&job=<id> (PR8, T2).
  const [params, setParams] = useSearchParams();
  const askedJob = params.get('job');
  // On a phone one part at a time, from the address: ?tab=eve&list=rem (04/12).
  const asked = params.get('list');
  const [strip, setStrip] = useState<Part>('rec');
  const part: Part | null = compact ? strip : (PARTS as readonly string[]).includes(asked ?? '') ? (asked as Part) : null;
  const goPart = (p: Part | null) => {
    const next = new URLSearchParams(params);
    if (p) next.set('list', p);
    else next.delete('list');
    setParams(next);
  };
  const menuRef = useRef<HTMLDivElement | null>(null);
  // Set while a reload comes from the poll below, so those reads do not keep the session awake.
  const polled = useRef(false);

  useEffect(() => {
    let active = true;
    const quiet = polled.current;
    Promise.all([jobsMeta(quiet), listJobs(projectId, quiet), failedRuns(7, quiet).catch(() => [])])
      .then(([m, list, runs]) => {
        if (!active) return;
        setMeta(m);
        setJobs(list);
        const ids = new Set(list.map((j) => j.id));
        setFailed(projectId ? runs.filter((r) => ids.has(r.job_id)) : runs);
        setError(null);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [version, projectId, setError]);

  // The job a notice points to opens once the list has it; a job that is gone shows nothing.
  const linkedJob = askedJob ? jobs.find((j) => j.id === askedJob) : undefined;
  const drawer: Editing = editing ?? (linkedJob ? { job: linkedJob } : null);

  function closeEditing() {
    setEditing(null);
    if (params.has('job')) {
      const next = new URLSearchParams(params);
      next.delete('job');
      setParams(next, { replace: true });
    }
  }

  // Titles of the cards that own jobs, and the board for the calendar.
  useEffect(() => {
    let active = true;
    getBoard(projectId, polled.current)
      .then((board) => {
        if (active) setCards(Object.values(board).flat());
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [version, projectId]);

  // The system's background work, on the page of all tasks only.
  useEffect(() => {
    // A poll while a job runs does not need these again.
    if (projectId || polled.current) return undefined;
    let active = true;
    getStatus()
      .then((s) => active && setLearning(s))
      .catch(() => undefined);
    listChannels()
      .then((c) => active && setChannels(c))
      .catch(() => active && setChannels([]));
    getBackup(true)
      .then((b) => active && setBackup(b))
      .catch(() => active && setBackup('error'));
    return () => {
      active = false;
    };
  }, [projectId, version]);

  // A job that runs is looked at again until it ends, the list also once the next job is due.
  const anyRunning = jobs.some((j) => j.running);
  const lookAgain = useCallback(async () => {
    polled.current = true;
    reload();
  }, []);
  usePoll(lookAgain, anyRunning ? POLL_MS : untilNextRun(jobs, now.getTime()), { now: false });
  // After the reads of a reload have started (effects run in order), the next one is the owner's.
  useEffect(() => {
    polled.current = false;
  }, [version]);

  // The "..." menu closes on a click elsewhere or Escape.
  useEffect(() => {
    if (!menu) return undefined;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === 'Escape' : !menuRef.current?.contains(e.target as Node)) setMenu(null);
    };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', close);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', close);
    };
  }, [menu]);

  async function run(fn: () => Promise<unknown>) {
    setMenu(null);
    try {
      await fn();
      setError(null);
    } catch (err) {
      setError(jobErrorMessage(err, t));
    }
    reload();
  }

  const named = useCardNames(cards);
  const cardTitle = useMemo(() => new Map(cards.map((c) => [c.id, c.title])), [cards]);
  const time = (iso: string, zone?: string) => formatDateTime(iso, { ...currentOptions(), timeZone: zone ?? timeZone });
  const tr = (key: string, options?: Record<string, unknown>) => t(key, options ?? {});

  // Nothing was read yet: that is not "none" (QA3-06; a phone being turned draws this anew too).
  const reading = meta === null && !error;
  const visible = jobs.filter((j) => !hidden.has(j.id) && matchesProject(j.project_id, filter));
  const reminders = visible.filter((j) => j.action === 'remind');
  const recurring = visible.filter((j) => j.action !== 'remind');

  const openCard = onOpenCard;

  function remove(job: Job) {
    setMenu(null);
    setHidden((h) => new Set(h).add(job.id));
    undo.push({
      text: t('tasks.undo.jobDeleted', { name: inNote(job.name) }),
      undo: () =>
        setHidden((h) => {
          const next = new Set(h);
          next.delete(job.id);
          return next;
        }),
      commit: async () => {
        await deleteJob(job.id);
        reload();
      },
    });
  }

  const row = (job: Job) => {
    const owner = job.card_id ? cardTitle.get(job.card_id) : undefined;
    return (
      <li key={job.id} className={job.enabled ? 'tk-job' : 'tk-job disabled'}>
        <div className="tk-job-main">
          <strong>{job.name}</strong>
          <span className="tk-readback-line">
            {describeJob(job, tr, clockText, (iso) => time(iso, job.timezone))}
          </span>
          <span className="tk-hint">
            {job.running
              ? t('tasks.eveTab.running')
              : job.next_run_at
                ? t('tasks.eveTab.next', { when: time(job.next_run_at, job.timezone) })
                : job.enabled
                  ? t('tasks.eveTab.next', { when: t('tasks.eveTab.never') })
                  : t('tasks.eveTab.paused')}
            {job.skip_until && ` · ${t('tasks.eveTab.skipped', { when: time(job.skip_until, job.timezone) })}`}
            {job.last_run_at && ` · ${t('tasks.eveTab.last', { when: time(job.last_run_at, job.timezone) })}`}
            {job.last_status && (
              <span className={`tk-status tk-status-${job.last_status}`}>
                {' '}
                {t(`tasks.eveTab.run.status.${job.last_status}`, { defaultValue: job.last_status })}
              </span>
            )}
          </span>
          {job.action === 'prompt' && job.tool_mode && (
            <span className={`tk-level tk-level-${job.tool_mode}`}>{t(`tasks.jobForm.levels.${job.tool_mode}`)}</span>
          )}
          {job.card_id && <span className="tk-hint">{t('tasks.eveTab.fromCard', { title: owner ?? '…' })}</span>}
          {!projectId && !filter && job.project_id && <ProjectLabel project={projects.get(job.project_id)} />}
        </div>
        <div className="tk-job-actions">
          {job.running ? (
            <button type="button" className="tk-chip" onClick={() => void run(() => stopJob(job.id))}>
              {t('tasks.eveTab.actions.stop')}
            </button>
          ) : job.card_id ? null : (
            <button type="button" className="tk-chip" onClick={() => void run(() => runJob(job.id))}>
              {t('tasks.eveTab.actions.run')}
            </button>
          )}
          {job.card_id ? (
            <button type="button" className="tk-chip" onClick={() => openCard(job.card_id as string)}>
              {t('tasks.eveTab.openCard')}
            </button>
          ) : (
            <>
              <button type="button" className="tk-chip" onClick={() => void run(() => patchJob(job.id, { enabled: !job.enabled }))}>
                {job.enabled ? t('tasks.eveTab.actions.pause') : t('tasks.eveTab.actions.resume')}
              </button>
              <div className="tk-menu-wrap" ref={menu === job.id ? menuRef : undefined}>
                <button
                  type="button"
                  className="tk-icon"
                  aria-haspopup="menu"
                  aria-expanded={menu === job.id}
                  aria-label={t('tasks.eveTab.more', { name: job.name })}
                  onClick={() => setMenu(menu === job.id ? null : job.id)}
                >
                  <MoreHorizontal aria-hidden="true" />
                </button>
                {menu === job.id && (
                  <div className="tk-menu" role="menu">
                    {job.schedule_kind !== 'once' && job.enabled && (
                      <button
                        type="button"
                        role="menuitem"
                        onClick={() => void run(() => (job.skip_until ? unskipJob(job.id) : skipJob(job.id)))}
                      >
                        {job.skip_until ? t('tasks.eveTab.actions.unskip') : t('tasks.eveTab.actions.skip')}
                      </button>
                    )}
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setMenu(null);
                        setEditing({ job });
                      }}
                    >
                      {t('tasks.eveTab.actions.edit')}
                    </button>
                    <button type="button" role="menuitem" onClick={() => void run(() => duplicateJob(job.id))}>
                      {t('tasks.eveTab.actions.duplicate')}
                    </button>
                    <button type="button" role="menuitem" className="danger" onClick={() => remove(job)}>
                      {t('tasks.eveTab.actions.delete')}
                    </button>
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </li>
    );
  };

  const pollingTrouble = (channels ?? []).filter((c) => c.enabled && (c.poll_failures ?? 0) >= 3);
  const onChannels = (channels ?? []).filter((c) => c.enabled);

  const jobDrawer = drawer && (
    <JobDrawer
      key={drawer.job?.id ?? 'new'}
      job={drawer.job}
      projectId={projectId}
      onSaved={() => {
        closeEditing();
        reload();
      }}
      onClose={closeEditing}
    />
  );

  if (phone) {
    if (drawer) return jobDrawer;
    const add = <BarButton icon={Plus} main label={t('tasks.eveTab.new')} onClick={() => setEditing({ job: null })} />;
    const trouble = (
      <>
        {meta && !meta.scheduler_running && <PhoneWarn text={t('tasks.jobs.schedulerOff')} />}
        {error && <p className="error">{t('tasks.error', { message: error })}</p>}
      </>
    );
    const jobMenu = (job: Job): SheetEntry[] =>
      job.card_id
        ? [
            ...(job.running
              ? [{ icon: Square, label: t('tasks.eveTab.actions.stop'), onSelect: () => void run(() => stopJob(job.id)) }]
              : []),
            { icon: SquareKanban, label: t('tasks.eveTab.openCard'), onSelect: () => openCard(job.card_id as string) },
          ]
        : [
            job.running
              ? { icon: Square, label: t('tasks.eveTab.actions.stop'), onSelect: () => void run(() => stopJob(job.id)) }
              : { icon: CirclePlay, label: t('tasks.eveTab.actions.run'), onSelect: () => void run(() => runJob(job.id)) },
            ...(job.schedule_kind !== 'once' && job.enabled
              ? [
                  {
                    icon: SkipForward,
                    label: job.skip_until ? t('tasks.eveTab.actions.unskip') : t('tasks.eveTab.actions.skip'),
                    onSelect: () => void run(() => (job.skip_until ? unskipJob(job.id) : skipJob(job.id))),
                  },
                ]
              : []),
            { icon: Pencil, label: t('tasks.eveTab.actions.edit'), onSelect: () => setEditing({ job }) },
            { icon: Copy, label: t('tasks.eveTab.actions.duplicate'), onSelect: () => void run(() => duplicateJob(job.id)) },
            '-',
            { icon: Trash2, label: t('tasks.eveTab.actions.delete'), danger: true, onSelect: () => remove(job) },
          ];
    const jobRow = (job: Job) => {
      const next = job.running
        ? t('tasks.eveTab.running')
        : job.skip_until
          ? t('tasks.eveTab.skipped', { when: time(job.skip_until, job.timezone) })
          : job.next_run_at
            ? t('tasks.eveTab.next', { when: time(job.next_run_at, job.timezone) })
            : job.enabled
              ? t('tasks.eveTab.next', { when: t('tasks.eveTab.never') })
              : t('tasks.eveTab.paused');
      const failedLast = job.last_status !== null && job.last_status !== undefined && job.last_status !== 'ok' && job.last_status !== 'running';
      return (
        <PhoneItem
          key={job.id}
          title={job.name}
          wrap
          sub={
            <>
              {describeJob(job, tr, clockText, (iso) => time(iso, job.timezone))} · {next}
              {failedLast && (
                <em> · {t(`tasks.eveTab.run.status.${job.last_status}`, { defaultValue: job.last_status ?? '' })}</em>
              )}
              {!projectId && job.project_id && projects.get(job.project_id) ? ` · ${projects.get(job.project_id)?.name}` : ''}
            </>
          }
          onOpen={() => (job.card_id ? openCard(job.card_id) : setEditing({ job }))}
          right={
            job.card_id ? undefined : (
              <PhoneSwitch
                label={t('tasks.phone.jobOn', { name: job.name })}
                checked={job.enabled}
                onChange={(on) => void run(() => patchJob(job.id, { enabled: on }))}
              />
            )
          }
          menu={jobMenu(job)}
          menuName={job.name}
        />
      );
    };
    const jobList = (list: Job[], empty: string) =>
      list.length === 0 ? <p className="ph-empty">{reading ? t('common.loading') : empty}</p> : <ul className="ph-list">{list.map(jobRow)}</ul>;
    const body = (shown: Part) => {
      switch (shown) {
        case 'rem':
          return jobList(reminders, t('tasks.eveTab.empty.reminders'));
        case 'rec':
          return jobList(recurring, t('tasks.eveTab.empty.recurring'));
        case 'err':
          return failed.length === 0 ? (
            <p className="ph-empty">{reading ? t('common.loading') : t('tasks.eveTab.empty.failed')}</p>
          ) : (
            <ul className="ph-list">
              {failed.map((r) => {
                const job = jobs.find((j) => j.id === r.job_id);
                return (
                  <PhoneItem
                    key={r.id}
                    title={r.job_name}
                    wrap
                    sub={
                      <>
                        {time(r.started_at)} · {t(`tasks.eveTab.run.trigger.${r.trigger}`)}
                        {r.error && <em> · {r.error}</em>}
                      </>
                    }
                    go={Boolean(r.card_id || job)}
                    onOpen={r.card_id ? () => openCard(r.card_id as string) : job ? () => setEditing({ job }) : undefined}
                  />
                );
              })}
            </ul>
          );
        case 'sys':
          return (
            <>
              <PageNote>{t('tasks.eveTab.system.note')}</PageNote>
              <ul className="ph-list">
                <PhoneItem
                  icon={Sparkles}
                  title={t('tasks.eveTab.system.learning')}
                  sub={
                    learning === null
                      ? t('common.loading')
                      : learning.enabled
                        ? t('tasks.eveTab.system.learningOn', { level: learning.level, runs: learning.runs })
                        : t('tasks.eveTab.system.off')
                  }
                  to="/learning"
                  go
                />
                <PhoneItem
                  icon={MessagesSquare}
                  title={t('tasks.eveTab.system.channels')}
                  wrap
                  sub={
                    channels === null
                      ? t('common.loading')
                      : onChannels.length === 0
                        ? t('tasks.eveTab.system.channelsNone')
                        : onChannels.map((c) =>
                            pollingTrouble.includes(c) ? (
                              <em key={c.id}>{t('tasks.eveTab.system.channelPolling', { label: c.label, count: c.poll_failures })} </em>
                            ) : (
                              <span key={c.id}>{t('tasks.eveTab.system.channelOk', { label: c.label, count: c.received_count })} </span>
                            ),
                          )
                  }
                  to="/channels"
                  go
                />
                <PhoneItem
                  icon={DatabaseBackup}
                  title={t('tasks.eveTab.system.backup')}
                  wrap
                  sub={
                    backup === null ? (
                      t('common.loading')
                    ) : backup === 'error' ? (
                      t('tasks.eveTab.system.backupUnknown')
                    ) : backup.last_backup ? (
                      <>
                        {t('tasks.eveTab.system.backupLast', {
                          at: formatDateTime(backup.last_backup.at),
                          result: t(backup.last_backup.ok ? 'tasks.eveTab.system.backupOk' : 'tasks.eveTab.system.backupBad'),
                          next: formatDateTime(backup.next_run),
                        })}
                        {backup.stale && <em> · {t('tasks.eveTab.system.backupStale')}</em>}
                      </>
                    ) : (
                      t('tasks.eveTab.system.backupNever', { next: formatDateTime(backup.next_run) })
                    )
                  }
                  to="/settings/backup"
                  go
                />
              </ul>
            </>
          );
        case 'calendar':
          return (
            <TasksCalendar
              cards={cards.filter((c) => c.column !== 'done')}
              jobs={visible}
              now={now}
              timeZone={timeZone}
              onOpenCard={openCard}
              onOpenJob={(job) => setEditing({ job })}
              renderCard={(card) => <TaskRow key={card.id} card={named(card)} now={now} timeZone={timeZone} onOpen={() => openCard(card.id)} />}
              phone
            />
          );
      }
    };
    const nameOf = (p: Part) => t(p === 'calendar' ? 'tasks.page.views.calendar' : `tasks.phone.eve.${p}`);

    if (compact) {
      return (
        <>
          {tabs}
          <PhoneChips<Part>
            label={t('tasks.phone.lists')}
            value={strip}
            onChange={setStrip}
            chips={PARTS.filter((p) => p !== 'sys').map((p) => ({
              id: p,
              label: nameOf(p),
              count: reading ? undefined : p === 'rem' ? reminders.length : p === 'rec' ? recurring.length : p === 'err' ? failed.length : undefined,
            }))}
            end={<BarButton icon={Plus} main label={t('tasks.eveTab.new')} onClick={() => setEditing({ job: null })} />}
          />
          {trouble}
          {body(strip)}
        </>
      );
    }
    if (part) {
      return (
        <>
          <PhoneHead title={nameOf(part)} back={{ label: t('tasks.phone.back'), onClick: () => goPart(null) }}>
            {part === 'rem' || part === 'rec' ? add : null}
          </PhoneHead>
          {trouble}
          {body(part)}
        </>
      );
    }
    return (
      <>
        <PhoneHead>{add}</PhoneHead>
        {tabs}
        {trouble}
        <nav className="ph-tiles" aria-label={t('tasks.phone.lists')}>
          <PhoneTile icon={Bell} tone="warn" label={nameOf('rem')} value={reading ? '…' : reminders.length} onOpen={() => goPart('rem')} />
          <PhoneTile icon={Repeat} label={nameOf('rec')} value={reading ? '…' : recurring.length} onOpen={() => goPart('rec')} />
          <PhoneTile
            icon={TriangleExclamationPoint}
            tone={failed.length > 0 ? 'err' : 'warn'}
            label={nameOf('err')}
            value={failed.length}
            onOpen={() => goPart('err')}
          />
          {!projectId && <PhoneTile icon={Cpu} tone="teal" label={t('tasks.phone.sysShort')} onOpen={() => goPart('sys')} />}
          <PhoneTile icon={CalendarDays} label={nameOf('calendar')} onOpen={() => goPart('calendar')} />
        </nav>
      </>
    );
  }

  return (
    <div className={editing ? 'tk-mine tk-with-drawer' : 'tk-mine'}>
      <div className="tk-main">
        <div className="tk-toolbar">
          <button type="button" className="tk-btn" onClick={() => setEditing({ job: null })}>
            <Plus aria-hidden="true" />
            {t('tasks.eveTab.new')}
          </button>
          {!projectId && <ProjectFilter projects={projects} value={filter} onChange={setFilter} />}
          {meta && !meta.scheduler_running && <span className="error">{t('tasks.jobs.schedulerOff')}</span>}
          <span className="spacer" />
          <div className="tk-seg" role="group" aria-label={t('tasks.page.viewLabel')}>
            {(['list', 'calendar'] as const).map((v) => (
              <button
                key={v}
                type="button"
                aria-pressed={view === v}
                onClick={() => {
                  setView(v);
                  try {
                    window.localStorage.setItem(VIEW_KEY, v);
                  } catch {
                    /* storage can be off */
                  }
                }}
              >
                {t(`tasks.page.views.${v}`)}
              </button>
            ))}
          </div>
        </div>
        {error && <p className="error">{t('tasks.error', { message: error })}</p>}

        {view === 'calendar' ? (
          <TasksCalendar
            cards={cards.filter((c) => c.column !== 'done')}
            jobs={visible}
            now={now}
            timeZone={timeZone}
            onOpenCard={openCard}
            onOpenJob={(job) => setEditing({ job })}
            renderCard={(card) => <CardFace card={named(card)} now={now} timeZone={timeZone} onOpen={(c) => openCard(c.id)} />}
          />
        ) : (
          <>
            <section className="tk-section" aria-labelledby="tk-sec-rem">
              <h2 id="tk-sec-rem">
                {t('tasks.eveTab.sections.reminders')} {!reading && <span className="tk-count">{reminders.length}</span>}
              </h2>
              {reminders.length === 0 ? <p className="tk-hint">{reading ? t('common.loading') : t('tasks.eveTab.empty.reminders')}</p> : <ul className="tk-jobs">{reminders.map(row)}</ul>}
            </section>
            <section className="tk-section" aria-labelledby="tk-sec-rec">
              <h2 id="tk-sec-rec">
                {t('tasks.eveTab.sections.recurring')} {!reading && <span className="tk-count">{recurring.length}</span>}
              </h2>
              {recurring.length === 0 ? <p className="tk-hint">{reading ? t('common.loading') : t('tasks.eveTab.empty.recurring')}</p> : <ul className="tk-jobs">{recurring.map(row)}</ul>}
            </section>
            {!projectId && (
              <section className="tk-section" aria-labelledby="tk-sec-sys">
                <h2 id="tk-sec-sys">{t('tasks.eveTab.sections.system')}</h2>
                <p className="tk-hint">{t('tasks.eveTab.system.note')}</p>
                <ul className="tk-jobs">
                  <li className="tk-job">
                    <div className="tk-job-main">
                      <strong>{t('tasks.eveTab.system.learning')}</strong>
                      <span className="tk-hint">
                        {learning === null
                          ? t('common.loading')
                          : learning.enabled
                            ? t('tasks.eveTab.system.learningOn', { level: learning.level, runs: learning.runs })
                            : t('tasks.eveTab.system.off')}
                      </span>
                    </div>
                    <div className="tk-job-actions">
                      <Link className="tk-chip" to="/learning">
                        {t('tasks.eveTab.system.open')}
                      </Link>
                    </div>
                  </li>
                  <li className="tk-job">
                    <div className="tk-job-main">
                      <strong>{t('tasks.eveTab.system.channels')}</strong>
                      {channels === null ? (
                        <span className="tk-hint">{t('common.loading')}</span>
                      ) : onChannels.length === 0 ? (
                        <span className="tk-hint">{t('tasks.eveTab.system.channelsNone')}</span>
                      ) : (
                        onChannels.map((c) => (
                          <span key={c.id} className={pollingTrouble.includes(c) ? 'tk-hint error' : 'tk-hint'}>
                            {pollingTrouble.includes(c)
                              ? t('tasks.eveTab.system.channelPolling', { label: c.label, count: c.poll_failures })
                              : t('tasks.eveTab.system.channelOk', { label: c.label, count: c.received_count })}
                          </span>
                        ))
                      )}
                    </div>
                    <div className="tk-job-actions">
                      <Link className="tk-chip" to="/channels">
                        {t('tasks.eveTab.system.open')}
                      </Link>
                    </div>
                  </li>
                  <li className="tk-job">
                    <div className="tk-job-main">
                      <strong>{t('tasks.eveTab.system.backup')}</strong>
                      {backup === null ? (
                        <span className="tk-hint">{t('common.loading')}</span>
                      ) : backup === 'error' ? (
                        <span className="tk-hint">{t('tasks.eveTab.system.backupUnknown')}</span>
                      ) : (
                        <>
                          <span className={backup.last_backup && !backup.last_backup.ok ? 'tk-hint error' : 'tk-hint'}>
                            {backup.last_backup
                              ? t('tasks.eveTab.system.backupLast', {
                                  at: formatDateTime(backup.last_backup.at),
                                  result: t(backup.last_backup.ok ? 'tasks.eveTab.system.backupOk' : 'tasks.eveTab.system.backupBad'),
                                  next: formatDateTime(backup.next_run),
                                })
                              : t('tasks.eveTab.system.backupNever', { next: formatDateTime(backup.next_run) })}
                          </span>
                          {backup.stale && backup.last_backup && (
                            <span className="tk-hint error">{t('tasks.eveTab.system.backupStale')}</span>
                          )}
                        </>
                      )}
                    </div>
                    <div className="tk-job-actions">
                      <Link className="tk-chip" to="/settings/backup">
                        {t('tasks.eveTab.system.open')}
                      </Link>
                    </div>
                  </li>
                </ul>
              </section>
            )}
            <section className="tk-section" aria-labelledby="tk-sec-err">
              <h2 id="tk-sec-err">
                {t('tasks.eveTab.sections.failed')} <span className="tk-count">{failed.length}</span>
              </h2>
              {failed.length === 0 ? (
                <p className="tk-hint">{reading ? t('common.loading') : t('tasks.eveTab.empty.failed')}</p>
              ) : (
                <ul className="tk-jobs">
                  {failed.map((r) => {
                    const job = jobs.find((j) => j.id === r.job_id);
                    return (
                      <li key={r.id} className="tk-job">
                        <div className="tk-job-main">
                          <strong>{r.job_name}</strong>
                          <span className="tk-hint">
                            {time(r.started_at)} · {t(`tasks.eveTab.run.trigger.${r.trigger}`)}
                          </span>
                          {r.error && <span className="error">{r.error}</span>}
                        </div>
                        <div className="tk-job-actions">
                          {r.card_id ? (
                            <button type="button" className="tk-chip" onClick={() => openCard(r.card_id as string)}>
                              {t('tasks.eveTab.openCard')}
                            </button>
                          ) : (
                            job && (
                              <button type="button" className="tk-chip" onClick={() => setEditing({ job })}>
                                {t('tasks.eveTab.run.title')}
                              </button>
                            )
                          )}
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>
          </>
        )}
      </div>
      {jobDrawer}
    </div>
  );
}
