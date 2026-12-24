// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// A task card opened in the right-hand drawer (round 10, C6), like a note in Second Brain and
// full screen on a phone: title, column, priority, project, due date and "remind me", labels,
// a Markdown description with the note toolbar, the checklist, links, and Eve working on it.
// Text saves itself 2 seconds after the last key; every other field saves at once.
import '../../notes/notes.css';
import { ArrowDown, ArrowUp, Bot, Eye, Pencil, Trash2, X } from 'lucide-react';
import { type DragEvent, type FormEvent, type KeyboardEvent, useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { ApiError } from '../../api';
import { Markdown } from '../../chat/Markdown';
import { PageNote, PhoneHead } from '../../shell/phone/PhoneBar';
import { PhoneAdd, PhoneFold, PhoneItem, PhoneSelect, PhoneTick, RowMenu } from '../../ui/phoneKit';
import { useForget, useKept, useKeptNote } from '../../ui/useKept';
import { isPhone, usePhone } from '../../ui/usePhone';
import { NoteEditor } from '../../notes/NoteEditor';
import { currentOptions, formatDateTime } from '../../ui/datetime';
import type { Project } from '../projects/api';
import {
  type Card,
  type CardLink,
  type CardPatch,
  cardLinks,
  cardRuns,
  COLUMNS,
  type ColumnId,
  delegateCard,
  getCard,
  type JobRun,
  listJobs,
  moveCard,
  patchCard,
  type Priority,
  type Subtask,
  undelegateCard,
} from './api';
import { CardLinks } from './CardLinks';
import { personOptions, useCardMeeting, useMembers } from './cardPeople';
import { DuePicker, type DueValue } from './DuePicker';
import { dueText } from './CardFace';
import { isOverdue } from './dates';
import { jobErrorMessage } from './errors';

export const AUTOSAVE_MS = 2000;
export const MAX_SUBTASKS = 50;
const EVE_POLL_MS = 5000;
const EVE_POLL_LATER_MS = 60_000;
/** A run closer than this is looked at every few seconds. */
const EVE_SOON_MS = 2 * 60_000;

type SaveState = 'saved' | 'dirty' | 'saving' | 'conflict' | 'error';

interface Props {
  cardId: string;
  timeZone: string;
  projects: Map<string, Project>;
  /** Hide the project field (the drawer is opened inside a project). */
  inProject?: boolean;
  onChanged: (card: Card) => void;
  /** The card moved to another column from the drawer (for the "Hoàn tác" toast). */
  onMoved: (card: Card, from: ColumnId, fromIndex: number) => void;
  onDelete: (card: Card) => void;
  onClose: () => void;
}

const sameSubtasks = (a: Subtask[], b: Subtask[]) => JSON.stringify(a) === JSON.stringify(b);

export function CardDrawer({ cardId, timeZone, projects, inProject, onChanged, onMoved, onDelete, onClose }: Props) {
  const { t } = useTranslation();
  const [card, setCard] = useState<Card | null>(null);
  const [gone, setGone] = useState(false);
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [mode, setMode] = useState<'view' | 'edit'>('view');
  const [state, setState] = useState<SaveState>('saved');
  const [problem, setProblem] = useState<string | null>(null);
  const [links, setLinks] = useState<CardLink[]>([]);
  const [runs, setRuns] = useState<JobRun[]>([]);
  useForget(`card.${cardId}.fold.`);
  const [labelDraft, setLabelDraft] = useKept(`card.${cardId}.label`, '');
  const [subDraft, setSubDraft] = useKept(`card.${cardId}.subtask`, '');
  const [dragged, setDragged] = useState<number | null>(null);
  const [eveError, setEveError] = useKeptNote<string | null>(`card.${cardId}.label.eveError`, null);
  const phone = usePhone();
  const members = useMembers();
  const meetingId = card?.meeting_id ?? null;
  const meeting = useCardMeeting(meetingId);
  const [eveAt, setEveAt] = useState<string | null>(null);

  const base = useRef<Card | null>(null);
  const text = useRef({ title: '', description: '' });
  const timer = useRef<number | null>(null);
  const chain = useRef<Promise<unknown>>(Promise.resolve());

  const adopt = useCallback(
    (next: Card, resetText: boolean) => {
      base.current = next;
      setCard(next);
      if (resetText) {
        setTitle(next.title);
        setDescription(next.description);
        text.current = { title: next.title, description: next.description };
      }
      onChanged(next);
    },
    [onChanged],
  );

  // Load the card, its links and Eve's runs (the drawer is made anew for each card).
  useEffect(() => {
    let active = true;
    Promise.all([getCard(cardId), cardLinks(cardId).catch(() => []), cardRuns(cardId).catch(() => [])])
      .then(([c, l, r]) => {
        if (!active) return;
        base.current = c;
        setCard(c);
        setTitle(c.title);
        setDescription(c.description);
        text.current = { title: c.title, description: c.description };
        setLinks(l);
        setRuns(r);
        setState('saved');
        if (!c.description && !isPhone()) setMode('edit');
      })
      .catch((err) => {
        if (active && err instanceof ApiError && err.status === 404) setGone(true);
      });
    return () => {
      active = false;
    };
  }, [cardId]);

  /** Send one change; changes never overlap, so each one carries the latest version. */
  const send = useCallback(
    (patch: Omit<CardPatch, 'version'>): Promise<boolean> => {
      const run = chain.current.then(async () => {
        const current = base.current;
        if (!current) return false;
        setState('saving');
        try {
          const saved = await patchCard(current.id, { ...patch, version: current.version });
          const typing = text.current.title !== saved.title || text.current.description !== saved.description;
          adopt(saved, false);
          setState(typing ? 'dirty' : 'saved');
          setProblem(null);
          return true;
        } catch (err) {
          if (err instanceof ApiError && err.status === 409) {
            // Someone else (Eve, another tab) changed it: load theirs, keep what is typed.
            try {
              const fresh = await getCard(current.id);
              base.current = fresh;
              setCard(fresh);
              onChanged(fresh);
            } catch {
              /* the next save shows the problem */
            }
            setState('conflict');
          } else {
            setState('error');
            setProblem(jobErrorMessage(err, t));
          }
          return false;
        }
      });
      chain.current = run.catch(() => undefined);
      return run;
    },
    [adopt, onChanged, t],
  );

  const saveText = useCallback(() => {
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = null;
    const current = base.current;
    if (!current) return Promise.resolve(true);
    const { title: nextTitle, description: nextDescription } = text.current;
    const patch: Omit<CardPatch, 'version'> = {};
    if (nextTitle.trim() && nextTitle !== current.title) patch.title = nextTitle;
    if (nextDescription !== current.description) patch.description = nextDescription;
    if (Object.keys(patch).length === 0) {
      setState('saved');
      return Promise.resolve(true);
    }
    return send(patch);
  }, [send]);

  function typed(next: { title?: string; description?: string }) {
    text.current = { ...text.current, ...next };
    if (next.title !== undefined) setTitle(next.title);
    if (next.description !== undefined) setDescription(next.description);
    setState('dirty');
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void saveText(), AUTOSAVE_MS);
  }

  // Leaving the drawer saves what is typed.
  useEffect(
    () => () => {
      if (timer.current !== null) void saveText();
    },
    [saveText],
  );

  // When Eve will start: the next run of the card's job.
  const queued = card?.eve_state === 'queued';
  useEffect(() => {
    if (!queued) return undefined;
    let active = true;
    listJobs()
      .then((jobs) => {
        const job = jobs.find((j) => j.card_id === cardId && j.action === 'prompt');
        if (active) setEveAt(job?.next_run_at ?? null);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [queued, cardId, card?.version]);

  // While Eve has the card, look again every few seconds; a run set for later is looked at
  // once a minute until it is close. These looks do not keep the session awake.
  const eveQueued = card?.eve_state === 'queued';
  const eveBusy = eveQueued || card?.eve_state === 'running';
  useEffect(() => {
    if (!eveBusy) return undefined;
    const later = eveQueued && eveAt !== null && Date.parse(eveAt) - Date.now() > EVE_SOON_MS;
    const id = window.setInterval(() => {
      Promise.all([getCard(cardId, true), cardRuns(cardId, true)])
        .then(([c, r]) => {
          if (base.current && c.version !== base.current.version && state === 'saved') adopt(c, true);
          else if (base.current && c.version !== base.current.version) {
            base.current = c;
            setCard(c);
            onChanged(c);
          }
          setRuns(r);
        })
        .catch(() => undefined);
    }, later ? EVE_POLL_LATER_MS : EVE_POLL_MS);
    return () => window.clearInterval(id);
  }, [eveBusy, eveQueued, eveAt, cardId, adopt, onChanged, state]);

  if (phone && (gone || !card))
    return (
      <section aria-label={t('tasks.drawer.title')} aria-busy={!gone}>
        <PhoneHead title={t('tasks.drawer.title')} back={{ label: t('tasks.drawer.close'), onClick: onClose }} bell={false} noHelp />
        <p className="ph-empty">{gone ? t('tasks.drawer.gone') : t('common.loading')}</p>
      </section>
    );
  if (gone)
    return (
      <aside className="tk-drawer" aria-label={t('tasks.drawer.title')}>
        <div className="tk-drawer-bar">
          <span className="spacer" />
          <button type="button" className="tk-icon" aria-label={t('tasks.drawer.close')} onClick={onClose}>
            <X aria-hidden="true" />
          </button>
        </div>
        <p className="tk-hint">{t('tasks.drawer.gone')}</p>
      </aside>
    );
  if (!card)
    return (
      <aside className="tk-drawer" aria-label={t('tasks.drawer.title')} aria-busy="true">
        <p className="tk-hint">{t('common.loading')}</p>
      </aside>
    );

  const people = personOptions(card, members, t('tasks.drawer.nobody'));
  const from =
    meeting?.gone || (card.source === 'meeting' && meetingId === null) ? (
      <span className="muted">{t('tasks.drawer.meetingGone')}</span>
    ) : (
      meeting && <Link to={`/meetings/${encodeURIComponent(meetingId ?? '')}`}>{meeting.title}</Link>
    );
  const subtasks = card.subtasks ?? [];
  const setSubtasks = (next: Subtask[]) => {
    if (!sameSubtasks(next, subtasks)) void send({ subtasks: next });
  };
  const moveSub = (from: number, to: number) => {
    if (to < 0 || to >= subtasks.length || from === to) return;
    const next = [...subtasks];
    const [item] = next.splice(from, 1);
    if (item) next.splice(to, 0, item);
    setSubtasks(next);
  };

  function addSubtask(event: FormEvent) {
    event.preventDefault();
    const value = subDraft.trim();
    if (!value || subtasks.length >= MAX_SUBTASKS) return;
    setSubDraft('');
    setSubtasks([...subtasks, { text: value, done: false }]);
  }

  function addLabel(event: FormEvent) {
    event.preventDefault();
    const value = labelDraft.trim().replace(/\s+/g, ' ').slice(0, 32);
    setLabelDraft('');
    if (!value || card?.labels.includes(value) || (card?.labels.length ?? 0) >= 10) return;
    void send({ labels: [...(card?.labels ?? []), value] });
  }

  async function changeColumn(column: ColumnId) {
    const current = base.current;
    if (!current || column === current.column) return;
    await saveText();
    const latest = base.current ?? current;
    try {
      const moved = await moveCard(latest.id, latest.version, column, 10000);
      adopt(moved, false);
      onMoved(moved, latest.column, latest.position);
    } catch (err) {
      setProblem(jobErrorMessage(err, t));
    }
  }

  function changeDue(value: DueValue) {
    const patch: Omit<CardPatch, 'version'> =
      value.due_at === null
        ? { clear_due: true, remind_minutes: null }
        : { due_at: value.due_at, due_all_day: value.due_all_day, remind_minutes: value.remind_minutes };
    void send(patch);
  }

  async function delegate(when: 'now' | 'due' | 'back') {
    setEveError(null);
    await saveText();
    try {
      const next = when === 'back' ? await undelegateCard(cardId) : await delegateCard(cardId, when);
      adopt(next, false);
      setRuns(await cardRuns(cardId).catch(() => runs));
    } catch (err) {
      setEveError(jobErrorMessage(err, t));
    }
  }

  const subKey = (index: number) => (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.altKey && (event.key === 'ArrowUp' || event.key === 'ArrowDown')) {
      event.preventDefault();
      moveSub(index, index + (event.key === 'ArrowUp' ? -1 : 1));
    }
  };

  const lastRun = runs[0];
  const saveLabel = {
    saved: t('tasks.drawer.saved'),
    saving: t('tasks.drawer.saving'),
    dirty: t('tasks.drawer.dirty'),
    conflict: t('tasks.drawer.conflict'),
    error: t('tasks.drawer.error', { message: problem ?? '' }),
  }[state];

  if (phone) {
    const busy = card.assignee === 'eve' && (card.eve_state === 'queued' || card.eve_state === 'running');
    return (
      <section className="tk-ph-card" aria-label={t('tasks.drawer.title')}>
        <PhoneHead
          title={t('tasks.drawer.title')}
          sub={state === 'conflict' || state === 'error' ? t('tasks.drawer.dirty') : saveLabel}
          back={{
            label: t('tasks.drawer.close'),
            onClick: () => {
              void saveText();
              onClose();
            },
          }}
          bell={false}
          partOnly
          menu={[{ icon: Trash2, label: t('tasks.drawer.delete'), danger: true, onSelect: () => onDelete(card) }]}
        />
        <PageNote text={`${t('tasks.drawer.descriptionHint')} ${t('tasks.eve.fenced')}`}>{null}</PageNote>
        <p className="visually-hidden" role="status">
          {saveLabel}
        </p>
        {(state === 'conflict' || state === 'error') && (
          <div className="sb-ph-trouble">
            <p className="error">{saveLabel}</p>
            <button
              type="button"
              className="secondary"
              onClick={() => {
                const current = base.current;
                if (!current) return;
                void send({ title: text.current.title || current.title, description: text.current.description });
              }}
            >
              {t('tasks.drawer.saveAgain')}
            </button>
          </div>
        )}
        {problem && state !== 'error' && <p className="error">{problem}</p>}
        <textarea
          className="tk-ph-title"
          aria-label={t('tasks.drawer.titleLabel')}
          value={title}
          rows={Math.min(4, Math.max(1, Math.ceil(title.length / 34)))}
          maxLength={300}
          enterKeyHint="done"
          onChange={(e) => typed({ title: e.target.value.replace(/\n/g, ' ') })}
          onKeyDown={(e) => {
            if (e.key !== 'Enter') return;
            e.preventDefault();
            e.currentTarget.blur();
          }}
          onBlur={() => void saveText()}
        />
        <ul className="ph-list">
          <PhoneSelect<ColumnId>
            title={t('tasks.drawer.column')}
            value={card.column}
            options={COLUMNS.map((c) => ({ value: c, label: t(`tasks.kanban.columns.${c}`) }))}
            onChange={(c) => void changeColumn(c)}
          />
          <PhoneFold
            name={`card.${cardId}.fold.due`}
            title={t('tasks.drawer.due')}
            value={
              card.due_at ? (
                <span className={isOverdue(card, new Date(), timeZone) ? 'tk-ph-late' : undefined}>{dueText(card, timeZone)}</span>
              ) : (
                t('tasks.due.none')
              )
            }
          >
            <div className="ph-form">
              <DuePicker
                value={{ due_at: card.due_at, due_all_day: Boolean(card.due_all_day), remind_minutes: card.remind_minutes ?? null }}
                onChange={changeDue}
                timeZone={timeZone}
              />
            </div>
          </PhoneFold>
          <PhoneSelect<Priority>
            title={t('tasks.drawer.priority')}
            value={card.priority}
            options={(['low', 'normal', 'high'] as const).map((x) => ({ value: x, label: t(`tasks.kanban.priority.${x}`) }))}
            onChange={(x) => void send({ priority: x })}
          />
          {people.length > 0 && (
            <PhoneSelect
              title={t('tasks.drawer.person')}
              value={card.member_id ?? ''}
              options={people}
              onChange={(x) => void send({ member_id: x || null })}
            />
          )}
          {!inProject && projects.size > 0 && (
            <PhoneSelect
              title={t('tasks.drawer.project')}
              value={card.project_id ?? ''}
              options={[
                { value: '', label: t('tasks.drawer.noProject') },
                ...[...projects.values()].map((x) => ({ value: x.id, label: x.name })),
              ]}
              onChange={(x) => void send({ project_id: x || null })}
            />
          )}
          <PhoneFold
            name={`card.${cardId}.fold.labels`}
            title={t('tasks.drawer.labels')}
            value={card.labels.join(', ') || t('tasks.phone.none')}
            unsaved={labelDraft.trim() !== ''}
            onLeave={() => setLabelDraft('')}
          >
            <form className="ph-form" onSubmit={addLabel}>
              {card.labels.length > 0 && (
                <div className="tk-ph-labels">
                  {card.labels.map((label) => (
                    <button
                      key={label}
                      type="button"
                      className="ph-chip"
                      aria-label={t('tasks.drawer.removeLabel', { label })}
                      onClick={() => void send({ labels: card.labels.filter((l) => l !== label) })}
                    >
                      {label}
                      <X aria-hidden="true" />
                    </button>
                  ))}
                </div>
              )}
              {card.labels.length < 10 && (
                <div className="sb-ph-newtag">
                  <input
                    aria-label={t('tasks.drawer.addLabel')}
                    placeholder={t('tasks.drawer.addLabel')}
                    value={labelDraft}
                    maxLength={32}
                    autoComplete="off"
                    onChange={(e) => setLabelDraft(e.target.value)}
                  />
                  <button type="submit" disabled={!labelDraft.trim()}>
                    {t('phone.add')}
                  </button>
                </div>
              )}
            </form>
          </PhoneFold>
        </ul>

        <h2 className="ph-h">
          {t('tasks.drawer.description')}
          <button
            type="button"
            onClick={() => {
              if (mode === 'edit') void saveText();
              setMode(mode === 'edit' ? 'view' : 'edit');
            }}
          >
            {mode === 'edit' ? t('tasks.drawer.preview') : t('tasks.drawer.edit')}
          </button>
        </h2>
        <div className="tk-ph-desc">
          {mode === 'edit' ? (
            <NoteEditor
              value={description}
              onChange={(value) => typed({ description: value })}
              onSaveNow={() => void saveText()}
              choices={[]}
              label={t('tasks.drawer.description')}
            />
          ) : description.trim() ? (
            <div className="sb-view">
              <Markdown text={description} />
            </div>
          ) : (
            <p className="muted">{t('tasks.phone.none')}</p>
          )}
        </div>

        <h2 className="ph-h">
          {t('tasks.drawer.subtasks')}
          {subtasks.length > 0 && (
            <span>
              {subtasks.filter((x) => x.done).length}/{subtasks.length}
            </span>
          )}
        </h2>
        {subtasks.length > 0 && (
          <ul className="ph-list">
            {subtasks.map((item, index) => (
              <PhoneSubtask
                key={item.id ?? index}
                item={item}
                first={index === 0}
                last={index === subtasks.length - 1}
                onChange={(next) => setSubtasks(subtasks.map((x, i) => (i === index ? next : x)))}
                onMove={(by) => moveSub(index, index + by)}
                onRemove={() => setSubtasks(subtasks.filter((_, i) => i !== index))}
              />
            ))}
          </ul>
        )}
        {subtasks.length < MAX_SUBTASKS && (
          <PhoneAdd
            label={t('tasks.drawer.addSubtask')}
            max={300}
            text={subDraft}
            onText={setSubDraft}
            onAdd={(value) => setSubtasks([...subtasks, { text: value, done: false }])}
          />
        )}

        {from && (
          <p className="tk-ph-from">
            {t('tasks.drawer.meeting')}: {from}
          </p>
        )}

        <h2 className="ph-h">{t('tasks.drawer.links')}</h2>
        <CardLinks
          cardId={card.id}
          links={links}
          onChange={(next) => {
            setLinks(next);
            void getCard(card.id).then((c) => adopt(c, false)).catch(() => undefined);
          }}
        />

        <h2 className="ph-h">{t('tasks.drawer.eve')}</h2>
        <div className="tk-ph-eve">
          {card.eve_state && (
            <p className={`tk-eve-state tk-eve-${card.eve_state}`} role="status">
              {card.eve_state === 'queued' && !eveAt
                ? t('tasks.card.eveQueued')
                : t(`tasks.eve.state.${card.eve_state}`, {
                    when: eveAt ? formatDateTime(eveAt, { ...currentOptions(), timeZone }) : '',
                  })}
            </p>
          )}
          {busy ? (
            <button type="button" className="secondary" onClick={() => void delegate('back')}>
              {t('tasks.eve.takeBack')}
            </button>
          ) : (
            <div className="tk-ph-two">
              <button type="button" className="tint" onClick={() => void delegate('now')}>
                {t('tasks.eve.delegateNow')}
              </button>
              <button type="button" className="secondary" disabled={!card.due_at} onClick={() => void delegate('due')}>
                {t('tasks.eve.delegateDue')}
              </button>
            </div>
          )}
          {eveError && <p className="error">{eveError}</p>}
          {lastRun && lastRun.status !== 'running' && (
            <>
              <p className="muted">
                {formatDateTime(lastRun.started_at)} · {t(`tasks.eveTab.run.status.${lastRun.status}`)}
              </p>
              {lastRun.error && <p className="error">{lastRun.error}</p>}
              {lastRun.output && (
                <div className="sb-view">
                  <Markdown text={lastRun.output} />
                </div>
              )}
            </>
          )}
        </div>
        {runs.length > 1 && (
          <ul className="ph-list">
            <PhoneFold name={`card.${cardId}.fold.runs`} title={t('tasks.eve.runs')} value={runs.length}>
              <ul className="ph-list">
                {runs.map((run) => (
                  <PhoneItem
                    key={run.id}
                    title={formatDateTime(run.started_at)}
                    wrap
                    sub={
                      <>
                        {t(`tasks.eveTab.run.status.${run.status}`)}
                        {run.error && <em> · {run.error}</em>}
                      </>
                    }
                  />
                ))}
              </ul>
            </PhoneFold>
          </ul>
        )}
        <p className="tk-ph-foot">
          {t('tasks.drawer.source', { source: t(`tasks.drawer.sources.${card.source}`, { defaultValue: card.source }) })} ·{' '}
          {t('tasks.drawer.created', { when: formatDateTime(card.created_at) })}
        </p>
      </section>
    );
  }

  return (
    <aside className="tk-drawer" aria-label={t('tasks.drawer.title')}>
      <div className="tk-drawer-bar">
        <p className={`tk-save tk-save-${state}`} role="status">
          {saveLabel}
        </p>
        {state === 'conflict' && (
          <button
            type="button"
            className="tk-chip"
            onClick={() => {
              const current = base.current;
              if (!current) return;
              void send({ title: text.current.title || current.title, description: text.current.description });
            }}
          >
            {t('tasks.drawer.saveAgain')}
          </button>
        )}
        <span className="spacer" />
        <button type="button" className="tk-icon" aria-label={t('tasks.drawer.delete')} title={t('tasks.drawer.delete')} onClick={() => onDelete(card)}>
          <Trash2 aria-hidden="true" />
        </button>
        <button
          type="button"
          className="tk-icon"
          aria-label={t('tasks.drawer.close')}
          title={t('tasks.drawer.close')}
          onClick={() => {
            void saveText();
            onClose();
          }}
        >
          <X aria-hidden="true" />
        </button>
      </div>

      <label className="tk-field">
        <span className="visually-hidden">{t('tasks.drawer.titleLabel')}</span>
        <input
          className="tk-title-input"
          value={title}
          maxLength={300}
          onChange={(e) => typed({ title: e.target.value })}
          onBlur={() => void saveText()}
        />
      </label>
      {problem && state !== 'error' && <p className="error">{problem}</p>}

      <div className="tk-meta-grid">
        <label className="tk-field">
          <span>{t('tasks.drawer.column')}</span>
          <select value={card.column} onChange={(e) => void changeColumn(e.target.value as ColumnId)}>
            {COLUMNS.map((c) => (
              <option key={c} value={c}>
                {t(`tasks.kanban.columns.${c}`)}
              </option>
            ))}
          </select>
        </label>
        <label className="tk-field">
          <span>{t('tasks.drawer.priority')}</span>
          <select value={card.priority} onChange={(e) => void send({ priority: e.target.value as Priority })}>
            {(['low', 'normal', 'high'] as const).map((p) => (
              <option key={p} value={p}>
                {t(`tasks.kanban.priority.${p}`)}
              </option>
            ))}
          </select>
        </label>
        {people.length > 0 && (
          <label className="tk-field">
            <span>{t('tasks.drawer.person')}</span>
            <select value={card.member_id ?? ''} onChange={(e) => void send({ member_id: e.target.value || null })}>
              {people.map((p) => (
                <option key={p.value} value={p.value}>
                  {p.label}
                </option>
              ))}
            </select>
          </label>
        )}
        {!inProject && projects.size > 0 && (
          <label className="tk-field">
            <span>{t('tasks.drawer.project')}</span>
            <select value={card.project_id ?? ''} onChange={(e) => void send({ project_id: e.target.value || null })}>
              <option value="">{t('tasks.drawer.noProject')}</option>
              {[...projects.values()].map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>

      <section className="tk-section">
        <h3>{t('tasks.drawer.due')}</h3>
        <DuePicker
          value={{ due_at: card.due_at, due_all_day: Boolean(card.due_all_day), remind_minutes: card.remind_minutes ?? null }}
          onChange={changeDue}
          timeZone={timeZone}
        />
      </section>

      <section className="tk-section">
        <h3>{t('tasks.drawer.labels')}</h3>
        <div className="sb-tags">
          {card.labels.map((label) => (
            <span key={label} className="sb-tag">
              {label}
              <button
                type="button"
                aria-label={t('tasks.drawer.removeLabel', { label })}
                onClick={() => void send({ labels: card.labels.filter((l) => l !== label) })}
              >
                <X aria-hidden="true" />
              </button>
            </span>
          ))}
          {card.labels.length < 10 && (
            <form onSubmit={addLabel}>
              <input
                className="sb-tag-input"
                aria-label={t('tasks.drawer.addLabel')}
                placeholder={t('tasks.drawer.addLabel')}
                value={labelDraft}
                maxLength={32}
                onChange={(e) => setLabelDraft(e.target.value)}
              />
            </form>
          )}
        </div>
      </section>

      <section className="tk-section">
        <div className="tk-section-head">
          <h3>{t('tasks.drawer.description')}</h3>
          <button
            type="button"
            className="tk-icon"
            aria-pressed={mode === 'edit'}
            aria-label={mode === 'edit' ? t('tasks.drawer.preview') : t('tasks.drawer.edit')}
            title={mode === 'edit' ? t('tasks.drawer.preview') : t('tasks.drawer.edit')}
            onClick={() => {
              if (mode === 'edit') void saveText();
              setMode(mode === 'edit' ? 'view' : 'edit');
            }}
          >
            {mode === 'edit' ? <Eye aria-hidden="true" /> : <Pencil aria-hidden="true" />}
          </button>
        </div>
        {mode === 'edit' ? (
          <>
            <NoteEditor
              value={description}
              onChange={(value) => typed({ description: value })}
              onSaveNow={() => void saveText()}
              choices={[]}
              label={t('tasks.drawer.description')}
            />
            <p className="tk-hint">{t('tasks.drawer.descriptionHint')}</p>
          </>
        ) : description.trim() ? (
          <div className="sb-view tk-desc">
            <Markdown text={description} />
          </div>
        ) : (
          <button type="button" className="tk-chip" onClick={() => setMode('edit')}>
            <Pencil aria-hidden="true" />
            {t('tasks.drawer.edit')}
          </button>
        )}
      </section>

      <section className="tk-section">
        <h3>
          {t('tasks.drawer.subtasks')}{' '}
          {subtasks.length > 0 && (
            <span className="muted">
              {subtasks.filter((s) => s.done).length}/{subtasks.length}
            </span>
          )}
        </h3>
        <ul className="tk-subtasks">
          {subtasks.map((item, index) => (
            <li
              key={item.id ?? index}
              draggable
              className={dragged === index ? 'dragging' : ''}
              onDragStart={() => setDragged(index)}
              onDragEnd={() => setDragged(null)}
              onDragOver={(e: DragEvent) => e.preventDefault()}
              onDrop={(e: DragEvent) => {
                e.preventDefault();
                if (dragged !== null) moveSub(dragged, index);
                setDragged(null);
              }}
            >
              <input
                type="checkbox"
                checked={item.done}
                aria-label={item.text}
                onChange={(e) => setSubtasks(subtasks.map((s, i) => (i === index ? { ...s, done: e.target.checked } : s)))}
              />
              <input
                className="tk-sub-text"
                defaultValue={item.text}
                maxLength={300}
                aria-label={item.text}
                onKeyDown={subKey(index)}
                onBlur={(e) => {
                  const value = e.target.value.trim();
                  if (value && value !== item.text)
                    setSubtasks(subtasks.map((s, i) => (i === index ? { ...s, text: value } : s)));
                }}
              />
              <button
                type="button"
                className="tk-icon"
                aria-label={t('tasks.drawer.subtaskUp', { text: item.text })}
                disabled={index === 0}
                onClick={() => moveSub(index, index - 1)}
              >
                <ArrowUp aria-hidden="true" />
              </button>
              <button
                type="button"
                className="tk-icon"
                aria-label={t('tasks.drawer.subtaskDown', { text: item.text })}
                disabled={index === subtasks.length - 1}
                onClick={() => moveSub(index, index + 1)}
              >
                <ArrowDown aria-hidden="true" />
              </button>
              <button
                type="button"
                className="tk-icon"
                aria-label={t('tasks.drawer.removeSubtask', { text: item.text })}
                onClick={() => setSubtasks(subtasks.filter((_, i) => i !== index))}
              >
                <X aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
        {subtasks.length < MAX_SUBTASKS && (
          <form onSubmit={addSubtask} className="tk-inline">
            <input
              aria-label={t('tasks.drawer.addSubtask')}
              placeholder={t('tasks.drawer.addSubtask')}
              value={subDraft}
              maxLength={300}
              onChange={(e) => setSubDraft(e.target.value)}
            />
          </form>
        )}
      </section>

      {from && (
        <section className="tk-section">
          <h3>{t('tasks.drawer.meeting')}</h3>
          <p className="tk-hint">{from}</p>
        </section>
      )}

      <section className="tk-section">
        <h3>{t('tasks.drawer.links')}</h3>
        <CardLinks
          cardId={card.id}
          links={links}
          onChange={(next) => {
            setLinks(next);
            void getCard(card.id).then((c) => adopt(c, false)).catch(() => undefined);
          }}
        />
      </section>

      <section className="tk-section tk-eve-box">
        <h3>
          <Bot aria-hidden="true" /> {t('tasks.drawer.eve')}
        </h3>
        {card.eve_state && (
          <p className={`tk-eve-state tk-eve-${card.eve_state}`} role="status">
            {card.eve_state === 'queued' && !eveAt
              ? t('tasks.card.eveQueued')
              : t(`tasks.eve.state.${card.eve_state}`, {
                  when: eveAt ? formatDateTime(eveAt, { ...currentOptions(), timeZone }) : '',
                })}
          </p>
        )}
        <div className="tk-actions">
          {card.assignee === 'eve' && (card.eve_state === 'queued' || card.eve_state === 'running') ? (
            <button type="button" className="tk-chip" onClick={() => void delegate('back')}>
              {t('tasks.eve.takeBack')}
            </button>
          ) : (
            <>
              <button type="button" className="tk-chip" onClick={() => void delegate('now')}>
                {t('tasks.eve.delegateNow')}
              </button>
              <button type="button" className="tk-chip" disabled={!card.due_at} onClick={() => void delegate('due')}>
                {t('tasks.eve.delegateDue')}
              </button>
            </>
          )}
        </div>
        {eveError && <p className="error">{eveError}</p>}
        <p className="tk-hint">{t('tasks.eve.fenced')}</p>
        {lastRun && lastRun.status !== 'running' && (
          <div className="tk-run-result">
            <h4>{t('tasks.eve.result')}</h4>
            <p className="tk-hint">
              {formatDateTime(lastRun.started_at)} · {t(`tasks.eveTab.run.status.${lastRun.status}`)}
            </p>
            {lastRun.error && <p className="error">{lastRun.error}</p>}
            {lastRun.output && (
              <div className="sb-view">
                <Markdown text={lastRun.output} />
              </div>
            )}
          </div>
        )}
        {runs.length > 1 && (
          <details>
            <summary>{t('tasks.eve.runs')}</summary>
            <ul className="tk-runs">
              {runs.map((run) => (
                <li key={run.id}>
                  {formatDateTime(run.started_at)} · {t(`tasks.eveTab.run.status.${run.status}`)}
                  {run.error && <span className="error"> · {run.error}</span>}
                </li>
              ))}
            </ul>
          </details>
        )}
      </section>

      <p className="tk-hint tk-foot">
        {t('tasks.drawer.source', {
          source: t(`tasks.drawer.sources.${card.source}`, { defaultValue: card.source }),
        })}{' '}
        · {t('tasks.drawer.created', { when: formatDateTime(card.created_at) })}
      </p>
    </aside>
  );
}

/** Phone: one subtask. Its words are typed over in place; moving and deleting wait behind "⋯". */
function PhoneSubtask({
  item,
  first,
  last,
  onChange,
  onMove,
  onRemove,
}: {
  item: Subtask;
  first: boolean;
  last: boolean;
  onChange: (next: Subtask) => void;
  onMove: (by: -1 | 1) => void;
  onRemove: () => void;
}) {
  const { t } = useTranslation();
  return (
    <li className={`ph-li plain tk-ph-sub${item.done ? ' done' : ''}`}>
      <PhoneTick label={item.text} checked={item.done} onChange={(done) => onChange({ ...item, done })} />
      <input
        defaultValue={item.text}
        maxLength={300}
        aria-label={item.text}
        enterKeyHint="done"
        onKeyDown={(e) => {
          if (e.key === 'Enter') e.currentTarget.blur();
        }}
        onBlur={(e) => {
          const value = e.target.value.trim();
          if (value && value !== item.text) onChange({ ...item, text: value });
        }}
      />
      <RowMenu
        name={item.text}
        items={[
          { icon: ArrowUp, label: t('phone.moveUp'), disabled: first, onSelect: () => onMove(-1) },
          { icon: ArrowDown, label: t('phone.moveDown'), disabled: last, onSelect: () => onMove(1) },
          '-',
          { icon: Trash2, label: t('tasks.phone.removeSub'), danger: true, onSelect: onRemove },
        ]}
      />
    </li>
  );
}
