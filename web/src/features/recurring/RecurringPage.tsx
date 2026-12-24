// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Việc định kỳ (v0.0.3 C8), as ma_nguon-mau's loops page: three tabs (Việc, Sự cố, Nhật ký), the
// loops of this Brain or of every Brain, 10 per page. A loop is saved OFF; "Toàn quyền" asks
// once for the note as saved; "Chạy ngay" lifts an automatic pause; one round runs in the whole
// server at a time, and "Dừng vòng đang chạy" stops it.
import { confirm } from '../../ui/confirm';
import {
  ArrowRight,
  Brain,
  CircleAlert,
  CircleCheck,
  CirclePause,
  CirclePlay,
  CircleStop,
  FilePlus2,
  MoveRight,
  Pencil,
  Plus,
  RefreshCw,
  Repeat,
  Search,
  Trash2,
  TriangleAlert,
  X,
} from 'lucide-react';
import { type ReactNode, type RefObject, useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { type TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';

import { listBrains, type BrainInfo } from '../../brains/api';
import { BarButton, PageNote, PhoneHead } from '../../shell/phone/PhoneBar';
import { type Column, DataTable } from '../../ui/DataTable';
import { formatDateTime } from '../../ui/datetime';
import { FieldError, focusFirstInvalid, invalidProps, RequiredMark } from '../../ui/FieldError';
import { PhoneFacts, PhoneItem, PhoneSwitch, PhoneTabs, usePart } from '../../ui/phoneKit';
import { Said, Sheet, type SheetEntry, SheetRows } from '../../ui/Sheet';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { useDialogKeys } from '../learning/dialog';
import '../skills/skills.css';
import {
  closeIncident,
  createLoop,
  deleteLoop,
  type Incidents,
  listIncidents,
  listLoops,
  type LoopInput,
  type LoopList,
  type LoopMode,
  type LoopRow,
  type LoopRun,
  loopRuns,
  moveLoop,
  runLoop,
  setLoopEnabled,
  stopRound,
  updateLoop,
} from './api';
import './i18n';
import './recurring.css';

const PAGE = 10;
const MODES: LoopMode[] = ['suggest', 'draft', 'full'];
type Tab = 'loops' | 'incidents' | 'log';

function message(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

/** The server's limits for a loop's rhythm (server/eve/loops/store.py). */
const MIN_INTERVAL = 5;
const MAX_INTERVAL = 7 * 24 * 60;

function every(minutes: number, t: TFunction): string {
  if (minutes % 1440 === 0) return t('recurring.everyDays', { count: minutes / 1440 });
  if (minutes % 60 === 0) return t('recurring.everyHours', { count: minutes / 60 });
  return t('recurring.everyMinutes', { count: minutes });
}

export function RecurringPage() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const tab = (['loops', 'incidents', 'log'].includes(params.get('tab') ?? '') ? params.get('tab') : 'loops') as Tab;
  const [all, setAll] = useState(false);
  const [data, setData] = useState<LoopList | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const phone = usePhone();
  const [editing, setEditing] = useState<LoopRow | 'new' | null>(null);
  const [confirmFull, setConfirmFull] = useState<{ row: LoopRow } | null>(null);
  const [moving, setMoving] = useState<LoopRow | null>(null);
  const [reading, setReading] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await listLoops(all));
      setFailed(null);
    } catch (err) {
      setFailed(t('recurring.loadFailed', { message: message(err) }));
    }
  }, [all, t]);

  useEffect(() => {
    let live = true;
    const fetch = () =>
      listLoops(all)
        .then((rows) => {
          if (!live) return;
          setData(rows);
          setFailed(null);
        })
        .catch((err: unknown) => live && setFailed(t('recurring.loadFailed', { message: message(err) })));
    void fetch();
    const timer = window.setInterval(() => void fetch(), 15000);
    return () => {
      live = false;
      window.clearInterval(timer);
    };
  }, [all, t]);

  const shown = useMemo(() => {
    const words = query.trim().toLocaleLowerCase();
    return (data?.loops ?? []).filter(
      (r) => !words || `${r.name} ${r.task} ${r.brain_label}`.toLocaleLowerCase().includes(words),
    );
  }, [data, query]);

  async function act(key: string, work: () => Promise<unknown>) {
    setBusy(key);
    setNotice(null);
    try {
      await work();
    } catch (err) {
      setNotice(message(err));
    } finally {
      setBusy(null);
      void load();
    }
  }

  function toggle(row: LoopRow, on: boolean) {
    if (on && row.needs_confirm) {
      setConfirmFull({ row });
      return;
    }
    void act(row.slug, () => setLoopEnabled(row.brain, row.slug, on, row.content_hash));
  }

  async function remove(row: LoopRow) {
    if (!(await confirm({ body: t('recurring.confirmDelete', { name: row.name }), tone: 'danger' }))) return;
    void act(row.slug, () => deleteLoop(row.brain, row.slug));
  }

  function setTab(next: Tab) {
    const p = new URLSearchParams(params);
    p.set('tab', next);
    setParams(p, { replace: true });
  }

  const handlers = (row: LoopRow): LoopHandlers => ({
    busy: busy === row.slug,
    onToggle: (on) => toggle(row, on),
    onRun: () => void act(row.slug, () => runLoop(row.brain, row.slug)),
    onEdit: () => setEditing(row),
    onDelete: () => void remove(row),
    onMove: () => setMoving(row),
  });

  // v0.1.11 (doc 07 section 10): a computer or tablet shows the loops as the shared table; a
  // phone shows rows (v0.1.29), the whole task opens with a press.
  const columns: Column<LoopRow>[] = [
    {
      id: 'name',
      header: t('recurring.col.name'),
      sort: (r) => r.name,
      cell: (r) => {
        const state = loopState(r);
        return (
          <div className="rc-cell">
            <div className="rc-cell-title">
              <b title={r.name}>{r.name}</b>
              <span className={`sbadge ${STATE_TONE[state]}`}>{t(`recurring.state.${state}`)}</span>
              {r.untrusted && <span className="sbadge warn plain">{t('recurring.untrusted')}</span>}
              {all && <span className="muted">{r.brain_label}</span>}
            </div>
            <p className="rc-task" title={r.task}>
              {r.task}
            </p>
            <LoopWarnings row={r} />
          </div>
        );
      },
    },
    {
      id: 'mode',
      header: t('recurring.col.mode'),
      width: '150px',
      secondary: true,
      sort: (r) => r.mode,
      cell: (r) => t(`recurring.mode.${r.mode}`),
    },
    {
      id: 'rhythm',
      header: t('recurring.col.rhythm'),
      width: '190px',
      secondary: true,
      sort: (r) => r.interval_minutes,
      cell: (r) => (
        <div className="rc-stack">
          <span>{every(r.interval_minutes, t)}</span>
          {r.quiet_hours && <span className="muted">{t('recurring.quiet', { hours: r.quiet_hours })}</span>}
          {r.max_runs_per_day > 0 && <span className="muted">{t('recurring.cap', { done: r.runs_today, max: r.max_runs_per_day })}</span>}
        </div>
      ),
    },
    {
      id: 'when',
      header: t('recurring.col.when'),
      width: '210px',
      secondary: true,
      sort: (r) => r.last_run_at ?? null,
      cell: (r) => (
        <div className="rc-stack muted">{r.last_run_at || r.next_at ? <LoopWhen row={r} /> : '–'}</div>
      ),
    },
    {
      id: 'actions',
      header: t('recurring.col.actions'),
      align: 'end',
      width: '236px',
      cell: (r) => <LoopActions row={r} h={handlers(r)} />,
    },
  ];

  const dialogs = (
    <>
      {editing && (
        <LoopEditor
          row={editing === 'new' ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            void load();
          }}
        />
      )}
      {confirmFull && (
        <FullDialog
          name={confirmFull.row.name}
          onClose={() => setConfirmFull(null)}
          onConfirm={() => {
            const row = confirmFull.row;
            setConfirmFull(null);
            void act(row.slug, () => setLoopEnabled(row.brain, row.slug, true, row.content_hash, true));
          }}
        />
      )}
      {moving && (
        <MoveDialog
          row={moving}
          onClose={() => setMoving(null)}
          onMoved={() => {
            setMoving(null);
            void load();
          }}
        />
      )}
    </>
  );

  if (phone) {
    const read = data?.loops.find((r) => `${r.brain}:${r.slug}` === reading) ?? null;
    const menu: SheetEntry[] =
      tab === 'loops'
        ? [
            {
              icon: Brain,
              label: t('recurring.phone.scope', { name: t(all ? 'recurring.allBrains' : 'recurring.thisBrain') }),
              sub: t('recurring.phone.scopeTo', { name: t(all ? 'recurring.thisBrain' : 'recurring.allBrains') }),
              onSelect: () => setAll(!all),
            },
            ...(data?.running
              ? [{ icon: CircleStop, label: t('recurring.stop'), disabled: busy === 'stop', onSelect: () => void act('stop', stopRound) }]
              : []),
            { icon: RefreshCw, label: t('recurring.phone.refresh'), onSelect: () => void load() },
          ]
        : [];
    return (
      <section className="page rc-page">
        <PhoneHead search={tab === 'loops' ? { value: query, onChange: setQuery, label: t('recurring.search') } : undefined} menu={menu}>
          {tab === 'loops' && <BarButton icon={Plus} main label={t('recurring.add')} onClick={() => setEditing('new')} />}
        </PhoneHead>
        <PageNote text={t(tab === 'incidents' ? 'recurring.incidentsHelp' : 'recurring.help')}>{null}</PageNote>
        <PhoneTabs
          label={t('recurring.tabs')}
          value={tab}
          onChange={setTab}
          tabs={(['loops', 'incidents', 'log'] as Tab[]).map((id) => ({ id, label: t(`recurring.tab.${id}`) }))}
        />
        {tab === 'loops' && (
          <>
            {failed && (
              <Said>
                <p className="error" role="alert">
                  {failed}
                </p>
              </Said>
            )}
            {notice && (
              <Said>
                <p className="error" role="alert">
                  {notice}
                </p>
              </Said>
            )}
            {data === null && !failed && (
              <p className="ph-empty" role="status">
                {t('common.loading')}
              </p>
            )}
            {data !== null && shown.length === 0 && (
              <p className="ph-empty">{t(query.trim() ? 'recurring.phone.noMatch' : 'recurring.empty')}</p>
            )}
            <LoopRows rows={shown} all={all} handlers={handlers} onRead={(row) => setReading(`${row.brain}:${row.slug}`)} />
          </>
        )}
        {tab === 'incidents' && <PhoneIncidents />}
        {tab === 'log' && <PhoneLog />}
        {read && <LoopSheet row={read} h={handlers(read)} onClose={() => setReading(null)} />}
        {dialogs}
      </section>
    );
  }

  return (
    <section className="page rc-page">
      <div className="tabs rc-tabs" role="tablist" aria-label={t('recurring.tabs')}>
        {(['loops', 'incidents', 'log'] as Tab[]).map((id) => (
          <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)}>
            {t(`recurring.tab.${id}`)}
          </button>
        ))}
      </div>

      {tab === 'loops' && (
        <>
          <div className="sk-toolbar">
            <label className="sk-search">
              <Search aria-hidden="true" />
              <span className="visually-hidden">{t('recurring.search')}</span>
              <input
                type="search"
                value={query}
                maxLength={200}
                placeholder={t('recurring.search')}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
            <label className="rc-scope">
              <span>{t('recurring.scope')}</span>
              <select value={all ? 'all' : 'this'} onChange={(e) => setAll(e.target.value === 'all')}>
                <option value="this">{t('recurring.thisBrain')}</option>
                <option value="all">{t('recurring.allBrains')}</option>
              </select>
            </label>
            <span className="spacer" />
            {data?.running && (
              <button
                type="button"
                className="secondary sk-btn"
                disabled={busy === 'stop'}
                onClick={() => void act('stop', stopRound)}
              >
                <CircleStop aria-hidden="true" />
                {t('recurring.stop')}
              </button>
            )}
            <button type="button" className="sk-btn" onClick={() => setEditing('new')}>
              <FilePlus2 aria-hidden="true" />
              {t('recurring.add')}
            </button>
          </div>
          <p className="muted sk-help">{t('recurring.help')}</p>
          {failed && (
            <p className="error" role="alert">
              {failed}
            </p>
          )}
          {notice && (
            <p className="error" role="alert">
              {notice}
            </p>
          )}
          {data === null && !failed && (
            <p className="muted" role="status">
              {t('common.loading')}
            </p>
          )}
          {data !== null && shown.length === 0 && <p className="muted">{t('recurring.empty')}</p>}
          {data !== null && shown.length > 0 && (
            <DataTable<LoopRow>
              id="loops"
              label={t('recurring.tableLabel')}
              columns={columns}
              rows={shown}
              rowKey={(r) => `${r.brain}:${r.slug}`}
              rowClass={(r) => (r.enabled ? '' : 'rc-row-off')}
              pageSize={25}
              defaultSort={{ id: 'name', dir: 'asc' }}
            />
          )}
        </>
      )}
      {tab === 'incidents' && <IncidentsTab />}
      {tab === 'log' && <LogTab />}

      {dialogs}
    </section>
  );
}

type LoopState = 'running' | 'broken' | 'paused' | 'on' | 'off';

function loopState(row: LoopRow): LoopState {
  return row.running ? 'running' : row.broken ? 'broken' : row.paused_at ? 'paused' : row.enabled ? 'on' : 'off';
}

/** Badge tone of each state (07 section 8): the words always say it too. */
const STATE_TONE: Record<LoopState, string> = { running: 'info', broken: 'warn', paused: 'warn', on: 'ok', off: 'plain' };

interface LoopHandlers {
  busy: boolean;
  onToggle: (on: boolean) => void;
  onRun: () => void;
  onEdit: () => void;
  onDelete: () => void;
  onMove: () => void;
}

/** The on/off switch and the four row buttons, shared by the table row and the phone card. */
function LoopActions({ row, h }: { row: LoopRow; h: LoopHandlers }) {
  const { t } = useTranslation();
  return (
    <div className="ibtn-row rc-actions">
      <label className="sk-switch">
        <span className="switch">
          <input
            type="checkbox"
            role="switch"
            checked={row.enabled}
            disabled={h.busy}
            aria-label={t('recurring.enabledFor', { name: row.name })}
            onChange={(e) => h.onToggle(e.target.checked)}
          />
          <span aria-hidden="true" />
        </span>
      </label>
      <button
        type="button"
        className="ibtn"
        disabled={h.busy || row.running || !!row.broken || row.needs_confirm}
        title={t('recurring.runNow')}
        aria-label={t('recurring.runNamed', { name: row.name })}
        onClick={h.onRun}
      >
        <CirclePlay aria-hidden="true" />
      </button>
      <button type="button" className="ibtn" title={t('recurring.edit')} aria-label={t('recurring.editNamed', { name: row.name })} onClick={h.onEdit}>
        <Pencil aria-hidden="true" />
      </button>
      <button type="button" className="ibtn" title={t('recurring.move')} aria-label={t('recurring.moveNamed', { name: row.name })} onClick={h.onMove}>
        <MoveRight aria-hidden="true" />
      </button>
      <button
        type="button"
        className="ibtn danger"
        disabled={h.busy || row.running}
        title={t('recurring.delete')}
        aria-label={t('recurring.deleteNamed', { name: row.name })}
        onClick={h.onDelete}
      >
        <Trash2 aria-hidden="true" />
      </button>
    </div>
  );
}

function LoopWhen({ row }: { row: LoopRow }) {
  const { t } = useTranslation();
  return (
    <>
      {row.last_run_at && (
        <span>
          {t('recurring.last', { when: formatDateTime(new Date(row.last_run_at)) })}
          {row.last_verify === 'pass' && ` · ${t('recurring.verifyPass')}`}
          {row.last_verify === 'fail' && ` · ${t('recurring.verifyFail')}`}
          {row.last_status === 'error' && ` · ${t('recurring.lastError')}`}
        </span>
      )}
      {row.next_at && <span>{t('recurring.nextRun', { when: formatDateTime(new Date(row.next_at)) })}</span>}
    </>
  );
}

function LoopWarnings({ row }: { row: LoopRow }) {
  const { t } = useTranslation();
  return (
    <>
      {row.paused_reason && <p className="rc-warn">⚠ {row.paused_reason}</p>}
      {row.needs_confirm && <p className="rc-warn">{t('recurring.needsConfirm')}</p>}
      {row.broken && <p className="rc-warn">{row.broken}</p>}
    </>
  );
}

/** "mỗi 12 giờ" at the start of a line. */
const upper = (text: string) => text.charAt(0).toLocaleUpperCase() + text.slice(1);

const STATE_ICON = { running: Repeat, broken: TriangleAlert, paused: CirclePause, on: Repeat, off: Repeat } as const;
const STATE_CLASS: Record<LoopState, string | undefined> = { running: undefined, broken: 'err', paused: 'warn', on: undefined, off: 'quiet' };

/** The loops on a phone: name, rhythm and mode, the switch, the rest behind "⋯". */
function LoopRows({
  rows,
  all,
  handlers,
  onRead,
}: {
  rows: readonly LoopRow[];
  all: boolean;
  handlers: (row: LoopRow) => LoopHandlers;
  onRead: (row: LoopRow) => void;
}) {
  const { t } = useTranslation();
  const { part, more } = usePart(rows, 40);
  if (rows.length === 0) return null;
  return (
    <>
      <ul className="ph-list">
        {part.map((row) => {
          const h = handlers(row);
          const state = loopState(row);
          const Icon = STATE_ICON[state];
          const facts = [upper(every(row.interval_minutes, t)), t(`recurring.mode.${row.mode}`)];
          if (state !== 'on' && state !== 'off') facts.unshift(t(`recurring.state.${state}`));
          if (all) facts.push(row.brain_label);
          return (
            <PhoneItem
              key={`${row.brain}:${row.slug}`}
              mark={<Icon className={STATE_CLASS[state]} aria-hidden="true" />}
              title={row.name}
              sub={facts.join(' · ')}
              onOpen={() => onRead(row)}
              right={<PhoneSwitch label={t('recurring.enabledFor', { name: row.name })} checked={row.enabled} disabled={h.busy} onChange={h.onToggle} />}
              menu={[
                { icon: CirclePlay, label: t('recurring.runNow'), disabled: h.busy || row.running || !!row.broken || row.needs_confirm, onSelect: h.onRun },
                { icon: Pencil, label: t('recurring.edit'), onSelect: h.onEdit },
                { icon: ArrowRight, label: t('recurring.phone.move'), onSelect: h.onMove },
                '-',
                { icon: Trash2, label: t('recurring.delete'), danger: true, disabled: h.busy || row.running, onSelect: h.onDelete },
              ]}
            />
          );
        })}
      </ul>
      {more}
    </>
  );
}

/** Everything about one loop: what it does each round, when it ran and runs again. */
function LoopSheet({ row, h, onClose }: { row: LoopRow; h: LoopHandlers; onClose: () => void }) {
  const { t } = useTranslation();
  const facts: [string, string][] = [
    [t('recurring.col.mode'), t(`recurring.mode.${row.mode}`)],
    [t('recurring.col.rhythm'), upper(every(row.interval_minutes, t))],
  ];
  if (row.quiet_hours) facts.push([t('recurring.phone.quiet'), row.quiet_hours]);
  if (row.max_runs_per_day > 0) facts.push([t('recurring.phone.today'), `${row.runs_today}/${row.max_runs_per_day}`]);
  if (row.last_run_at) {
    const verdict =
      row.last_status === 'error'
        ? t('recurring.lastError')
        : row.last_verify === 'pass'
          ? t('recurring.verifyPass')
          : row.last_verify === 'fail'
            ? t('recurring.verifyFail')
            : '';
    facts.push([t('recurring.phone.last'), [formatDateTime(new Date(row.last_run_at)), verdict].filter(Boolean).join(' · ')]);
  }
  if (row.next_at) facts.push([t('recurring.phone.next'), formatDateTime(new Date(row.next_at))]);
  return (
    <Sheet title={row.name} onClose={onClose}>
      <p className="sheet-text rc-read">{row.task}</p>
      <div className="sheet-text rc-read-warn">
        {row.untrusted && <p className="rc-warn">{upper(t('recurring.untrusted'))}</p>}
        <LoopWarnings row={row} />
      </div>
      <PhoneFacts facts={facts} />
      <div className="ph-row">
        <button
          type="button"
          className="secondary grow"
          onClick={() => {
            onClose();
            h.onEdit();
          }}
        >
          {t('recurring.edit')}
        </button>
        <button type="button" className="grow" disabled={h.busy || row.running || !!row.broken || row.needs_confirm} onClick={h.onRun}>
          {t(row.running ? 'recurring.state.running' : 'recurring.runNow')}
        </button>
      </div>
    </Sheet>
  );
}

/** Incidents of background work, on a phone. */
function PhoneIncidents() {
  const { t } = useTranslation();
  const [data, setData] = useState<Incidents | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reading, setReading] = useState<number | string | null>(null);
  const load = useCallback(() => {
    listIncidents()
      .then(setData)
      .catch((err: unknown) => setError(message(err)));
  }, []);
  useEffect(load, [load]);
  const one = [...(data?.open ?? []), ...(data?.recent ?? [])].find((i) => i.id === reading) ?? null;
  const isOpen = data?.open.some((i) => i.id === reading) ?? false;
  const cause = (id: string) => t(`recurring.cause.${id}`, { defaultValue: id });
  return (
    <>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {data && data.by_cause.length > 0 && (
        <p className="ph-h">
          <span>
            {t('recurring.last24')} {data.by_cause.map((c) => `${cause(c.cause)} ${c.count}`).join(' · ')}
          </span>
        </p>
      )}
      {data && data.open.length === 0 && <p className="ph-empty">{t('recurring.noIncidents')}</p>}
      {data && data.open.length > 0 && (
        <ul className="ph-list">
          {data.open.map((i) => (
            <PhoneItem
              key={i.id}
              mark={<TriangleAlert className="warn" aria-hidden="true" />}
              title={i.title}
              sub={`${upper(cause(i.cause))} · ${formatDateTime(new Date(i.created_at))}`}
              onOpen={() => setReading(i.id)}
              go
            />
          ))}
        </ul>
      )}
      {data && data.recent.length > 0 && (
        <>
          <h2 className="ph-h">{t('recurring.recentIncidents', { count: data.recent.length })}</h2>
          <ul className="ph-list">
            {data.recent.map((i) => (
              <PhoneItem
                key={i.id}
                mark={<CircleCheck className="quiet" aria-hidden="true" />}
                title={i.title}
                sub={`${upper(t(`recurring.decision.${i.decision}`))} · ${formatDateTime(new Date(i.created_at))}`}
                onOpen={() => setReading(i.id)}
                go
              />
            ))}
          </ul>
        </>
      )}
      {one && (
        <Sheet title={one.title} onClose={() => setReading(null)}>
          <p className="sheet-text rc-read">{one.note || one.error}</p>
          <PhoneFacts
            facts={[
              [t('recurring.phone.source'), t(`recurring.source.${one.source}`, { defaultValue: one.source })],
              [t('recurring.phone.cause'), cause(one.cause)],
              [t('recurring.phone.decision'), t(`recurring.decision.${one.decision}`) + (one.retried ? `, ${t('recurring.retried')}` : '')],
              [t('recurring.phone.at'), formatDateTime(new Date(one.created_at))],
            ]}
          />
          {isOpen && (
            <div className="ph-row">
              <button
                type="button"
                className="grow"
                onClick={() => {
                  setReading(null);
                  void closeIncident(one.id).then(load);
                }}
              >
                {t('recurring.handled')}
              </button>
            </div>
          )}
        </Sheet>
      )}
    </>
  );
}

/** The rounds that ran, on a phone; what a round said opens with a press. */
function PhoneLog() {
  const { t } = useTranslation();
  const [runs, setRuns] = useState<LoopRun[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reading, setReading] = useState<LoopRun | null>(null);
  useEffect(() => {
    loopRuns()
      .then(setRuns)
      .catch((err: unknown) => setError(message(err)));
  }, []);
  const { part, more } = usePart(runs ?? [], 40);
  const status = (r: LoopRun) => t(`recurring.run.${r.status}`, { defaultValue: r.status });
  return (
    <>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {runs && runs.length === 0 && <p className="ph-empty">{t('recurring.noRuns')}</p>}
      {part.length > 0 && (
        <ul className="ph-list">
          {part.map((r) => (
            <PhoneItem
              key={r.id}
              mark={
                r.status === 'error' || r.verify === 'fail' ? (
                  <CircleAlert className={r.status === 'error' ? 'err' : 'warn'} aria-hidden="true" />
                ) : r.status === 'ok' ? (
                  <CircleCheck className="ok" aria-hidden="true" />
                ) : (
                  <Repeat className="quiet" aria-hidden="true" />
                )
              }
              title={r.name}
              sub={[upper(status(r)), formatDateTime(new Date(r.started_at)), t(`recurring.trigger.${r.trigger}`, { defaultValue: r.trigger })].join(' · ')}
              onOpen={() => setReading(r)}
              go
            />
          ))}
        </ul>
      )}
      {more}
      {reading && (
        <Sheet title={reading.name} onClose={() => setReading(null)}>
          {(reading.summary || reading.error) && <p className="sheet-text rc-read">{reading.error || reading.summary}</p>}
          {reading.refused && (
            <div className="sheet-text rc-read-warn">
              <p className="rc-warn">{t('recurring.refused', { tools: reading.refused })}</p>
            </div>
          )}
          <PhoneFacts
            facts={[
              [t('recurring.phone.result'), upper(status(reading))],
              ...(reading.verify
                ? ([
                    [
                      t('recurring.phone.check'),
                      [t(reading.verify === 'pass' ? 'recurring.verifyPass' : 'recurring.verifyFail'), reading.verify_reason].filter(Boolean).join(': '),
                    ],
                  ] as [string, string][])
                : []),
              [t('recurring.phone.at'), formatDateTime(new Date(reading.started_at))],
              [t('recurring.phone.trigger'), t(`recurring.trigger.${reading.trigger}`, { defaultValue: reading.trigger })],
            ]}
          />
        </Sheet>
      )}
    </>
  );
}

interface DialogProps {
  title: string;
  onClose: () => void;
  children: ReactNode;
  foot: ReactNode;
  first: RefObject<HTMLElement | null>;
  /** Text not saved yet: on a phone the sheet asks before it closes. */
  unsaved?: boolean;
}

/** A sheet from the bottom edge on a phone, a dialog elsewhere. */
function Dialog(props: DialogProps) {
  const phone = usePhone();
  if (!phone) return <BoxDialog {...props} />;
  return (
    <Sheet title={props.title} className="fold rc-sheet" unsaved={props.unsaved} onClose={props.onClose}>
      {props.children}
      <div className="ph-row rc-foot">{props.foot}</div>
    </Sheet>
  );
}

function BoxDialog({
  title,
  onClose,
  children,
  foot,
  first,
}: DialogProps) {
  const { t } = useTranslation();
  const titleId = useId();
  const box = useRef<HTMLDivElement>(null);
  useDialogKeys(box, first, onClose);
  return createPortal(
    <div className="key-scrim" onPointerDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="key-dialog sk-dialog" role="dialog" aria-modal="true" aria-labelledby={titleId} ref={box} tabIndex={-1}>
        <div className="key-dialog-head">
          <h2 id={titleId}>{title}</h2>
          <button type="button" className="ibtn" onClick={onClose} aria-label={t('recurring.close')}>
            <X aria-hidden="true" />
          </button>
        </div>
        <div className="key-dialog-body sk-dialog-body">{children}</div>
        <div className="sk-dialog-foot">{foot}</div>
      </div>
    </div>,
    document.body,
  );
}

function FullDialog({ name, onClose, onConfirm }: { name: string; onClose: () => void; onConfirm: () => void }) {
  const { t } = useTranslation();
  const first = useRef<HTMLButtonElement>(null);
  return (
    <Dialog
      title={t('recurring.fullTitle')}
      onClose={onClose}
      first={first}
      foot={
        <>
          <button type="button" className="secondary" ref={first} onClick={onClose}>
            {t('common.cancel')}
          </button>
          <button type="button" onClick={onConfirm}>
            {t('recurring.fullConfirm')}
          </button>
        </>
      }
    >
      <p>{t('recurring.fullText', { name })}</p>
    </Dialog>
  );
}

function LoopEditor({ row, onClose, onSaved }: { row: LoopRow | null; onClose: () => void; onSaved: () => void }) {
  const { t } = useTranslation();
  const first = useRef<HTMLInputElement>(null);
  const [start] = useState<LoopInput>(() => ({
    name: row?.name ?? '',
    task: row?.task ?? '',
    mode: row?.mode ?? 'suggest',
    interval_minutes: row?.interval_minutes ?? 120,
    quiet_hours: row?.quiet_hours ?? '',
    max_runs_per_day: row?.max_runs_per_day ?? 0,
    notify: row?.notify ?? true,
  }));
  const [form, setForm] = useKept<LoopInput>(`loop.${row?.slug ?? 'new'}`, start);
  const [askFull, setAskFull] = useState(false);
  const [error, setError] = useKeptNote<string | null>(`loop.${row?.slug ?? 'new'}.error`, null);
  const [saving, setSaving] = useState(false);
  const formRef = useRef<HTMLFormElement>(null);
  type Wrong = { name?: string; task?: string; interval?: string };
  const [wrong, setWrong] = useState<Wrong>({});

  // UI-045/UI-046: Save stays pressable; a missing or out-of-range field gets a line under it and
  // the cursor. The server would quietly round a rhythm under 5 minutes up to 5 (loops/store.py).
  function check(): Wrong {
    const out: Wrong = {};
    if (!form.name.trim()) out.name = t('common.form.required', { field: t('recurring.form.name') });
    if (!form.task.trim()) out.task = t('common.form.required', { field: t('recurring.form.task') });
    const n = form.interval_minutes;
    if (!Number.isInteger(n) || n < MIN_INTERVAL || n > MAX_INTERVAL)
      out.interval = t('recurring.form.interval', { min: MIN_INTERVAL, max: MAX_INTERVAL });
    return out;
  }

  async function save(confirmFull: boolean) {
    const found = check();
    setWrong(found);
    if (Object.keys(found).length) {
      setAskFull(false);
      focusFirstInvalid(formRef.current);
      return;
    }
    if (form.mode === 'full' && !confirmFull) {
      setAskFull(true);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const input = { ...form, confirm_full: confirmFull, base_hash: row?.content_hash ?? null };
      if (row) await updateLoop(row.brain, row.slug, input);
      else await createLoop(input);
      onSaved();
    } catch (err) {
      setError(message(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      title={row ? t('recurring.editTitle', { name: row.name }) : t('recurring.newTitle')}
      unsaved={JSON.stringify(form) !== JSON.stringify(start)}
      onClose={onClose}
      first={first}
      foot={
        <>
          <button type="button" className="secondary" onClick={onClose}>
            {t('common.cancel')}
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={() => void save(false)}
          >
            {t('recurring.save')}
          </button>
        </>
      }
    >
      <form ref={formRef} className="sk-form" noValidate onSubmit={(e) => e.preventDefault()}>
        <div className="field-wrap">
          <label>
            <span>
              {t('recurring.field.name')}
              <RequiredMark />
            </span>
            <input
              ref={first}
              value={form.name}
              maxLength={80}
              aria-required="true"
              {...invalidProps('rc-name-error', wrong.name)}
              onChange={(e) => {
                setForm({ ...form, name: e.target.value });
                if (wrong.name) setWrong({ ...wrong, name: undefined });
              }}
            />
          </label>
          <FieldError id="rc-name-error" text={wrong.name} />
        </div>
        <div className="field-wrap">
          <label>
            <span>
              {t('recurring.field.task')}
              <RequiredMark />
            </span>
            <textarea
              rows={6}
              value={form.task}
              maxLength={6000}
              placeholder={t('recurring.field.taskHint')}
              aria-required="true"
              {...invalidProps('rc-task-error', wrong.task)}
              onChange={(e) => {
                setForm({ ...form, task: e.target.value });
                if (wrong.task) setWrong({ ...wrong, task: undefined });
              }}
            />
          </label>
          <FieldError id="rc-task-error" text={wrong.task} />
        </div>
        <fieldset className="rc-modes">
          <legend>{t('recurring.field.mode')}</legend>
          {MODES.map((m) => (
            <label key={m}>
              <input
                type="radio"
                name="loop-mode"
                checked={form.mode === m}
                onChange={() => setForm({ ...form, mode: m })}
              />
              <span>
                <b>{t(`recurring.mode.${m}`)}</b> <span className="muted">{t(`recurring.modeHint.${m}`)}</span>
              </span>
            </label>
          ))}
        </fieldset>
        <div className="rc-row">
          <div className="field-wrap">
            <label>
              <span>{t('recurring.field.interval')}</span>
              <input
                type="number"
                min={MIN_INTERVAL}
                max={MAX_INTERVAL}
                step={1}
                value={Number.isNaN(form.interval_minutes) ? '' : form.interval_minutes}
                {...invalidProps('rc-interval-error', wrong.interval)}
                onChange={(e) => {
                  setForm({ ...form, interval_minutes: e.target.value === '' ? NaN : Number(e.target.value) });
                  if (wrong.interval) setWrong({ ...wrong, interval: undefined });
                }}
              />
            </label>
            <FieldError id="rc-interval-error" text={wrong.interval} />
          </div>
          <label>
            <span>{t('recurring.field.quiet')}</span>
            <input
              value={form.quiet_hours}
              maxLength={10}
              placeholder="23-07"
              onChange={(e) => setForm({ ...form, quiet_hours: e.target.value })}
            />
          </label>
          <label>
            <span>{t('recurring.field.cap')}</span>
            <input
              type="number"
              min={0}
              max={1000}
              value={form.max_runs_per_day}
              onChange={(e) => setForm({ ...form, max_runs_per_day: Number(e.target.value) })}
            />
          </label>
        </div>
        <label className="sk-replace">
          <input type="checkbox" checked={form.notify} onChange={(e) => setForm({ ...form, notify: e.target.checked })} />
          <span>{t('recurring.field.notify')}</span>
        </label>
        {!row && <p className="muted">{t('recurring.savedOff')}</p>}
        {askFull && (
          <div className="rc-confirm" role="alert">
            <p>{t('recurring.fullText', { name: form.name })}</p>
            <button type="button" onClick={() => void save(true)}>
              {t('recurring.fullConfirm')}
            </button>
          </div>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </form>
    </Dialog>
  );
}

function MoveDialog({ row, onClose, onMoved }: { row: LoopRow; onClose: () => void; onMoved: () => void }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const first = useRef<HTMLSelectElement>(null);
  const [brains, setBrains] = useState<BrainInfo[]>([]);
  const [to, setTo] = useState('');
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    listBrains()
      .then((list) => {
        const others = list.brains.filter((b) => b.id !== row.brain);
        setBrains(others);
        setTo(others[0]?.id ?? '');
      })
      .catch((err: unknown) => setError(message(err)));
  }, [row.brain]);
  if (phone) {
    return (
      <Sheet title={t('recurring.moveTitle', { name: row.name })} onClose={onClose}>
        <h3 className="sheet-sub">{t('recurring.moveTo')}</h3>
        {brains.length === 0 && !error && <p className="sheet-text">{t('recurring.noOtherBrain')}</p>}
        <SheetRows
          onClose={() => undefined}
          items={brains.map((b) => ({
            id: b.id,
            icon: Brain,
            label: b.label,
            onSelect: () =>
              void moveLoop(row.brain, row.slug, b.id)
                .then(onMoved)
                .catch((err: unknown) => setError(message(err))),
          }))}
        />
        {error && (
          <p className="error sheet-text" role="alert">
            {error}
          </p>
        )}
      </Sheet>
    );
  }
  return (
    <Dialog
      title={t('recurring.moveTitle', { name: row.name })}
      onClose={onClose}
      first={first}
      foot={
        <>
          <button type="button" className="secondary" onClick={onClose}>
            {t('common.cancel')}
          </button>
          <button
            type="button"
            disabled={!to}
            onClick={() =>
              void moveLoop(row.brain, row.slug, to)
                .then(onMoved)
                .catch((err: unknown) => setError(message(err)))
            }
          >
            {t('recurring.move')}
          </button>
        </>
      }
    >
      {brains.length === 0 && !error && <p className="muted">{t('recurring.noOtherBrain')}</p>}
      {brains.length > 0 && (
        <label className="sk-form">
          <span>{t('recurring.moveTo')}</span>
          <select ref={first} value={to} onChange={(e) => setTo(e.target.value)}>
            {brains.map((b) => (
              <option key={b.id} value={b.id}>
                {b.label}
              </option>
            ))}
          </select>
        </label>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </Dialog>
  );
}

function IncidentsTab() {
  const { t } = useTranslation();
  const [data, setData] = useState<Incidents | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    listIncidents()
      .then(setData)
      .catch((err: unknown) => setError(message(err)));
  }, []);
  useEffect(load, [load]);
  return (
    <div className="rc-incidents">
      <p className="muted sk-help">{t('recurring.incidentsHelp')}</p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {data && data.by_cause.length > 0 && (
        <p className="sk-meta">
          {t('recurring.last24')}{' '}
          {data.by_cause.map((c) => (
            <span key={c.cause} className="sbadge plain">
              {t(`recurring.cause.${c.cause}`, { defaultValue: c.cause })}: {c.count}
            </span>
          ))}
        </p>
      )}
      <h2>{t('recurring.openIncidents')}</h2>
      {data && data.open.length === 0 && <p className="muted">{t('recurring.noIncidents')}</p>}
      <ul className="sk-list">
        {data?.open.map((i) => (
          <li key={i.id} className="sk-item">
            <div className="sk-main">
              <div className="sk-title">
                <b>{i.title}</b>
                <span className="sbadge plain">{t(`recurring.source.${i.source}`, { defaultValue: i.source })}</span>
                <span className="sbadge brand plain">{t(`recurring.decision.${i.decision}`)}</span>
              </div>
              <p className="sk-desc">{i.note || i.error}</p>
              <p className="muted sk-meta">
                <span>{formatDateTime(new Date(i.created_at))}</span>
                <span>{t(`recurring.cause.${i.cause}`, { defaultValue: i.cause })}</span>
                {i.retried && <span>{t('recurring.retried')}</span>}
              </p>
            </div>
            <div className="sk-actions">
              <button type="button" className="secondary" onClick={() => void closeIncident(i.id).then(load)}>
                {t('recurring.handled')}
              </button>
            </div>
          </li>
        ))}
      </ul>
      {data && data.recent.length > 0 && (
        <details className="rc-recent">
          <summary>{t('recurring.recentIncidents', { count: data.recent.length })}</summary>
          <ul className="sk-list">
            {data.recent.map((i) => (
              <li key={i.id} className="sk-item off">
                <div className="sk-main">
                  <div className="sk-title">
                    <b>{i.title}</b>
                    <span className="sbadge plain">{t(`recurring.decision.${i.decision}`)}</span>
                  </div>
                  <p className="muted sk-meta">
                    <span>{formatDateTime(new Date(i.created_at))}</span>
                    <span>{i.error}</span>
                  </p>
                </div>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

function LogTab() {
  const { t } = useTranslation();
  const [runs, setRuns] = useState<LoopRun[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [page, setPage] = useState(0);
  useEffect(() => {
    loopRuns()
      .then(setRuns)
      .catch((err: unknown) => setError(message(err)));
  }, []);
  const pages = Math.max(1, Math.ceil((runs?.length ?? 0) / PAGE));
  return (
    <div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {runs && runs.length === 0 && <p className="muted">{t('recurring.noRuns')}</p>}
      <ul className="sk-list">
        {runs?.slice(page * PAGE, page * PAGE + PAGE).map((r) => (
          <li key={r.id} className="sk-item">
            <div className="sk-main">
              <div className="sk-title">
                <b>{r.name}</b>
                <span className={`sbadge brand plain rc-run-${r.status}`}>{t(`recurring.run.${r.status}`, { defaultValue: r.status })}</span>
                {r.verify && (
                  <span className="sbadge plain">
                    {r.verify === 'pass' ? t('recurring.verifyPass') : t('recurring.verifyFail')}
                  </span>
                )}
                <span className="muted">
                  {formatDateTime(new Date(r.started_at))} · {t(`recurring.trigger.${r.trigger}`, { defaultValue: r.trigger })}
                </span>
              </div>
              {(r.summary || r.error) && <p className="rc-summary">{r.error || r.summary}</p>}
              {r.verify_reason && <p className="muted">{r.verify_reason}</p>}
              {r.refused && <p className="rc-warn">{t('recurring.refused', { tools: r.refused })}</p>}
            </div>
          </li>
        ))}
      </ul>
      {pages > 1 && (
        <nav className="rc-pager" aria-label={t('recurring.pages')}>
          <button type="button" className="secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>
            {t('recurring.prev')}
          </button>
          <span className="muted">{t('recurring.pageOf', { page: page + 1, pages })}</span>
          <button type="button" className="secondary" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>
            {t('recurring.nextPage')}
          </button>
        </nav>
      )}
    </div>
  );
}
