// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Nội dung" (v0.1.30, EVE-171, EVE-172): what Eve found in the words. The owner corrects it, chooses the
// tasks with their person and date, and approves; only then are they given out.
import { Check, ChevronRight, FileText, FolderLock, Pencil, Plus, RotateCcw, SquareCheckBig, X } from 'lucide-react';
import { type KeyboardEvent, type ReactNode, useEffect, useId, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { currentOptions, formatDate, formatDateTime, formatDayMonth } from '../../ui/datetime';
import { PhoneAdd } from '../../ui/phoneKit';
import { confirm } from '../../ui/confirm';
import { useKept } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { type Meeting, type Member, nameAmong, type Note, type NoteKind, patchMeeting, type Task, type TaskPatch } from './api';
import { meetingError, type Place, placeName, PlaceTag, shortClock, usePeople } from './common';
import { forgetDraft, hasDraft, useDraft } from './drafts';
import { MemberBox } from './MemberBox';
import { Step } from './MeetingParts';
import type { ReviewDesk } from './useReview';

/** A line of the meeting: when, by whom and what. */
export interface Quote {
  ms: number;
  who: string;
  text: string;
}
export type Quotes = ReadonlyMap<number, Quote>;
type Play = ((ms: number) => void) | undefined;

const NOTE_MAX = 600;
const TASK_MAX = 300;
/** Times shown behind one item. */
const TIMES = 3;
/** Unread stretches named in the question before approving. */
const GAPS = 5;
const NEW = '+';

/** A day without a time is the same day everywhere. */
const dateOf = (day: string, format = formatDate) => format(`${day}T00:00:00Z`, { ...currentOptions(), timeZone: 'UTC' });
const given = (tasks: readonly Task[]) => tasks.filter((task) => task.chosen && !task.dropped);
const isOpen = (task: Task) => task.member_id === null;
const rowId = (task: Task) => `mt-task-${task.id}`;

// -- on the way there ----------------------------------------------------------------------------

/** How far Eve is, or why there is nothing yet with the way to start. */
export function NoReview({ meeting, desk }: { meeting: Meeting; desk: ReviewDesk }) {
  const { t } = useTranslation();
  if (meeting.status === 'reading') {
    const { done, total } = meeting.progress ?? { done: 0, total: 1 };
    const last = done >= total - 1;
    return (
      <div className="mt-card">
        <h2>{t('meetings.read.title')}</h2>
        <progress value={done} max={total} aria-label={t('meetings.read.parts', { done, total })} />
        <div role="status">
          <Step state={last ? 'done' : 'now'} text={last ? t('meetings.read.found') : t('meetings.read.finding', { done, total: total - 1 })} />
          <Step state={last ? 'now' : 'next'} text={t('meetings.read.summing')} />
        </div>
        {meeting.wait_until && (
          <p className="note-warn" role="status">
            {t('meetings.read.wait', { when: formatDateTime(meeting.wait_until) })}
          </p>
        )}
        <p className="muted small">{t('meetings.read.close')}</p>
      </div>
    );
  }
  const reason = meeting.review_error;
  return (
    <div className="mt-card">
      <h2>{t('meetings.review.tab')}</h2>
      <p className={reason ? undefined : 'muted'}>
        {reason ? t([`meetings.read.reasons.${reason}`, 'meetings.read.reasons.generic']) : t('meetings.read.none')}
      </p>
      {desk.error && (
        <p className="error" role="alert">
          {desk.error}
        </p>
      )}
      <div className="mt-two">
        {reason === 'no_model' && (
          <Link className="secondary" to="/settings/models">
            {t('meetings.hear.models')}
          </Link>
        )}
        <button type="button" disabled={desk.busy} onClick={() => void desk.write()}>
          {reason ? <RotateCcw aria-hidden="true" /> : <FileText aria-hidden="true" />}
          {t(reason ? 'meetings.hear.retry' : 'meetings.read.start')}
        </button>
      </div>
    </div>
  );
}

// -- the draft -----------------------------------------------------------------------------------

export function ReviewBody({
  meeting,
  projects,
  desk,
  quotes,
  onPlay,
  onChanged,
  onAgain,
}: {
  meeting: Meeting;
  projects: readonly Place[];
  desk: ReviewDesk;
  quotes: Quotes;
  onPlay: Play;
  onChanged: (meeting: Meeting) => void;
  /** Have the draft written anew, after asking. */
  onAgain: () => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [people, addPerson] = usePeople(meeting);
  const [text, setText] = useDraft(`meetings.review.${meeting.id}.add`, '');
  /** The task someone new is added for. */
  const [adding, setAdding] = useKept<number | null>(`meetings.review.${meeting.id}.person`, null);
  const { review } = desk;
  if (!review)
    return desk.error ? (
      <p className="error" role="alert">
        {desk.error}
      </p>
    ) : (
      <p className="muted">{t('common.loading')}</p>
    );
  const fixed = meeting.status === 'approved';
  const tasks = fixed ? review.tasks.filter((task) => task.card_id !== null) : review.tasks;
  const main = tasks.filter((task) => fixed || !task.minor);
  const minor = tasks.filter((task) => !fixed && task.minor);
  const addFor = review.tasks.find((task) => task.id === adding);
  const notes = (kind: NoteKind) => (
    <Block key={kind} kind={kind} meetingId={meeting.id} notes={review.notes.filter((n) => n.kind === kind)} quotes={quotes} onPlay={onPlay} onSave={desk.writeNotes} />
  );
  const rows = (some: readonly Task[]) => (
    <ul className="mt-list">
      {some.map((task) =>
        fixed ? (
          <GivenRow key={task.id} task={task} quotes={quotes} onPlay={onPlay} />
        ) : task.dropped ? (
          <li key={task.id} className="mt-dropped" role="status">
            <span>{t('meetings.review.dropped', { text: task.text })}</span>
            <button type="button" className="secondary" onClick={() => desk.change(task, { dropped: false })}>
              {t('meetings.review.back')}
            </button>
          </li>
        ) : (
          <TaskRow
            key={task.id}
            task={task}
            people={people}
            quotes={quotes}
            onPlay={onPlay}
            onChange={(patch) => desk.change(task, patch)}
            onNew={() => setAdding(task.id)}
          />
        ),
      )}
    </ul>
  );
  const add = (value: string) => {
    setText('');
    desk.add(value);
  };

  return (
    <div className="mt-review">
      {review.place && <PlaceOffer meeting={meeting} place={review.place} projects={projects} onChanged={onChanged} onDone={desk.reload} />}
      {review.stale && fixed && <p className="note-warn">{t('meetings.review.staleDone')}</p>}
      {review.unheard.length > 0 && !fixed && (
        <div className="note-warn">
          {review.unheard.map(([from, to]) => (
            <span key={from} className="mt-unread">
              {t('meetings.review.unheard', { from: shortClock(from), to: shortClock(to) })}
            </span>
          ))}
        </div>
      )}
      {(review.stale || review.missing.length > 0) && !fixed && (
        <div className="note-warn mt-offer">
          <span>
            {review.stale && t('meetings.review.stale')}
            {review.missing.map(([from, to]) => (
              <span key={from} className="mt-unread">
                {t('meetings.review.missing', { from: shortClock(from), to: shortClock(to) })}
              </span>
            ))}
          </span>
          <button type="button" className="secondary" disabled={desk.busy} onClick={onAgain}>
            <RotateCcw aria-hidden="true" />
            {t('meetings.review.again')}
          </button>
        </div>
      )}
      {desk.error && (
        <p className="error" role="alert">
          {desk.error}
        </p>
      )}
      <div className="mt-blocks">
        {notes('summary')}
        <div className="mt-main">
          {notes('decision')}
          {notes('open')}
        </div>
      </div>
      <section className="mt-tasks" aria-label={t('meetings.review.tasks')}>
        <h2>
          {t('meetings.review.tasks')} {!fixed && <small>{t('meetings.review.chosen', { count: given(review.tasks).length })}</small>}
        </h2>
        {main.length > 0 ? rows(main) : <p className="muted">{t(fixed ? 'meetings.review.noneGiven' : 'meetings.review.noTasks')}</p>}
        {minor.length > 0 && (
          <>
            <h3>{t('meetings.review.minor')}</h3>
            {rows(minor)}
          </>
        )}
        {!fixed &&
          (phone ? (
            <PhoneAdd label={t('meetings.review.add')} max={TASK_MAX} text={text} onText={setText} onAdd={add} />
          ) : (
            <form
              className="mt-add"
              onSubmit={(event) => {
                event.preventDefault();
                if (text.trim()) add(text.trim());
              }}
            >
              <input aria-label={t('meetings.review.add')} placeholder={t('meetings.review.add')} maxLength={TASK_MAX} value={text} onChange={(e) => setText(e.target.value)} />
              <button type="submit" className="secondary" disabled={!text.trim()}>
                <Plus aria-hidden="true" />
                {t('meetings.review.add')}
              </button>
            </form>
          ))}
      </section>
      {addFor && (
        <MemberBox
          member={null}
          projects={projects}
          onClose={() => setAdding(null)}
          onSaved={(member) => {
            setAdding(null);
            if (!member) return;
            addPerson(member);
            desk.change(addFor, { member });
          }}
        />
      )}
    </div>
  );
}

/** What is about to happen, and the button that does it. */
export function ReviewFoot({ meeting, projects, desk, onMinutes }: { meeting: Meeting; projects: readonly Place[]; desk: ReviewDesk; onMinutes: () => void }) {
  const { t } = useTranslation();
  const phone = usePhone();
  if (!desk.review) return null;
  const place = <PlaceTag projectId={meeting.project_id} projects={projects} />;
  if (meeting.status === 'approved')
    return (
      <div className="mt-count">
        <p role="status">
          {t('meetings.review.approved', { count: meeting.given })}
          {place}
        </p>
        {!phone && (
          <Link className="secondary" to="/tasks">
            <SquareCheckBig aria-hidden="true" />
            {t('meetings.review.openTasks')}
          </Link>
        )}
        <button type="button" onClick={onMinutes}>
          <FileText aria-hidden="true" />
          {t('meetings.paper.openTab')}
        </button>
      </div>
    );
  const { tasks, missing, unheard } = desk.review;
  const chosen = given(tasks);
  const open = chosen.filter(isOpen);
  async function approve() {
    // A phone leaves the keyboard open: what is being typed belongs to the draft too.
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    if (!(await desk.settled())) return;
    const adding = `meetings.review.${meeting.id}.add`;
    const typed = hasDraft(adding) ? [t('meetings.review.typed')] : [];
    const gaps = [
      ...unheard.map(([from, to]) => t('meetings.review.unheard', { from: shortClock(from), to: shortClock(to) })),
      ...missing.map(([from, to]) => t('meetings.review.missing', { from: shortClock(from), to: shortClock(to) })),
    ];
    const agreed =
      gaps.length + typed.length === 0 ||
      (await confirm({
        title: t(gaps.length > 0 ? 'meetings.review.gapsTitle' : 'meetings.review.typedTitle'),
        body: [
          ...gaps.slice(0, GAPS),
          ...(gaps.length > GAPS ? [t('meetings.review.gapsMore', { count: gaps.length - GAPS })] : []),
          ...(gaps.length > 0 ? [t('meetings.review.gapsText')] : []),
          ...typed,
        ].join('\n'),
        confirmLabel: t('meetings.review.approveOnly'),
      }));
    if (agreed) desk.approve();
  }
  const first = open[0];
  return (
    <div className="mt-count">
      <p role="status">
        {first ? (
          <button
            type="button"
            className="btn-link mt-left"
            onClick={() => {
              const row = document.getElementById(rowId(first));
              row?.scrollIntoView({ block: 'center' });
              row?.querySelector('select')?.focus({ preventScroll: true });
            }}
          >
            {t(phone ? 'meetings.review.openShort' : 'meetings.review.open', { count: open.length })}
            <ChevronRight aria-hidden="true" />
          </button>
        ) : chosen.length > 0 ? (
          t('meetings.review.ready', { count: chosen.length })
        ) : (
          t('meetings.review.nothing')
        )}
        {place}
      </p>
      <button
        type="button"
        disabled={open.length > 0 || desk.busy}
        onClick={() => void approve()}
      >
        <Check aria-hidden="true" />
        {t(chosen.length > 0 || first ? 'meetings.review.approve' : 'meetings.review.approveOnly')}
      </button>
    </div>
  );
}

function PlaceOffer({
  meeting,
  place,
  projects,
  onChanged,
  onDone,
}: {
  meeting: Meeting;
  place: { project_id: string; people: number; terms: number };
  projects: readonly Place[];
  onChanged: (meeting: Meeting) => void;
  onDone: () => void;
}) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const alike = [
    place.people > 0 ? t('meetings.review.samePeople', { count: place.people }) : '',
    place.terms > 0 ? t('meetings.review.sameTerms', { count: place.terms }) : '',
  ].filter(Boolean);
  async function answer(patch: { project_id: string } | { place_ok: true }) {
    setBusy(true);
    setError(null);
    try {
      onChanged(await patchMeeting(meeting.id, patch));
      onDone();
    } catch (err) {
      setError(meetingError(err, t));
      setBusy(false);
    }
  }
  return (
    <div className="mt-note mt-place-offer">
      <FolderLock aria-hidden="true" />
      <div>
        <b>{t('meetings.review.like', { name: placeName(place.project_id, projects, t) })}</b>
        <p>{t('meetings.review.likeWhy', { alike: alike.join(', ') })}</p>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </div>
      <div className="mt-two">
        <button type="button" disabled={busy} onClick={() => void answer({ project_id: place.project_id })}>
          {t('meetings.review.moveThere')}
        </button>
        <button type="button" className="secondary" disabled={busy} onClick={() => void answer({ place_ok: true })}>
          {t('meetings.review.stay')}
        </button>
      </div>
    </div>
  );
}

function Times({ lines, quotes, onPlay }: { lines: readonly number[]; quotes: Quotes; onPlay: Play }) {
  const { t } = useTranslation();
  const said = lines.flatMap((id) => quotes.get(id) ?? []).slice(0, TIMES);
  return (
    <>
      {said.map((quote) => {
        const time = shortClock(quote.ms);
        return onPlay ? (
          <button key={quote.ms} type="button" className="mt-time" aria-label={t('meetings.words.playAt', { time })} title={`${quote.who}: ${quote.text}`} onClick={() => onPlay(quote.ms)}>
            {time}
          </button>
        ) : (
          <time key={quote.ms} className="mt-time" title={`${quote.who}: ${quote.text}`}>
            {time}
          </time>
        );
      })}
    </>
  );
}

/** "Tóm tắt", "Quyết định" or "Còn để ngỏ". It is changed as one text, a line for each item. */
function Block({
  kind,
  meetingId,
  notes,
  quotes,
  onPlay,
  onSave,
}: {
  kind: NoteKind;
  meetingId: string;
  notes: readonly Note[];
  quotes: Quotes;
  onPlay: Play;
  onSave: ReviewDesk['writeNotes'];
}) {
  const { t } = useTranslation();
  // Eve wrote other ones meanwhile: what was typed over the old ones does not come back.
  const key = `meetings.review.${meetingId}.${kind}.${notes.map((n) => n.id).join('-')}`;
  const [text, setText] = useDraft<string | null>(key, null);
  const [busy, setBusy] = useState(false);
  const title = t(`meetings.review.blocks.${kind}`);
  const lines = (text ?? '').split('\n').filter((line) => line.trim());
  const long = lines.some((line) => line.trim().length > NOTE_MAX);
  async function save() {
    setBusy(true);
    if (await onSave(kind, lines, notes.map((n) => n.text))) {
      forgetDraft(key);
      setText(null);
    }
    setBusy(false);
  }
  return (
    <section className="mt-card" aria-label={title}>
      <div className="mt-block-head">
        <h2>{title}</h2>
        {text === null && (
          <button type="button" className="btn-link" aria-label={`${t('meetings.review.edit')}: ${title}`} onClick={() => setText(notes.map((n) => n.text).join('\n'))}>
            <Pencil aria-hidden="true" />
            {t('meetings.review.edit')}
          </button>
        )}
      </div>
      {text !== null ? (
        <div className="mt-edit">
          <textarea autoFocus rows={5} aria-label={title} value={text} onChange={(e) => setText(e.target.value)} />
          <small className="muted">{t(long ? 'meetings.review.tooLong' : 'meetings.review.perLine', { max: NOTE_MAX })}</small>
          <div className="mt-form-end">
            <span className="spacer" />
            <button type="button" className="secondary" onClick={() => setText(null)}>
              {t('common.cancel')}
            </button>
            <button type="button" disabled={busy || long} onClick={() => void save()}>
              {t('meetings.save')}
            </button>
          </div>
        </div>
      ) : notes.length > 0 ? (
        <ul className="mt-points">
          {notes.map((note) => (
            <li key={note.id}>
              {note.text} <Times lines={note.lines} quotes={quotes} onPlay={onPlay} />
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">{t(`meetings.review.empty.${kind}`)}</p>
      )}
    </section>
  );
}

/** What was typed is sent when the field is left. */
function TaskText({ task, onChange }: { task: Task; onChange: (patch: TaskPatch) => void }) {
  const { t } = useTranslation();
  const [text, setText] = useKept<string | null>(`meetings.task.${task.id}`, null);
  const leave = () => {
    const next = text?.trim().replace(/\s+/g, ' ');
    setText(null);
    if (next && next !== task.text) onChange({ text: next });
  };
  // The phone was turned while typing: the field was drawn anew, without being left.
  const [left] = useState(() => leave);
  useEffect(() => left(), [left]);
  return (
    <textarea
      rows={1}
      maxLength={TASK_MAX}
      aria-label={t('meetings.review.text')}
      value={text ?? task.text}
      onChange={(e) => setText(e.target.value.replace(/\n/g, ' '))}
      onBlur={leave}
      onKeyDown={(e: KeyboardEvent<HTMLTextAreaElement>) => {
        if (e.key !== 'Enter' || e.nativeEvent.isComposing) return;
        e.preventDefault();
        e.currentTarget.blur();
      }}
    />
  );
}

function TaskRow({
  task,
  people,
  quotes,
  onPlay,
  onChange,
  onNew,
}: {
  task: Task;
  people: readonly Member[];
  quotes: Quotes;
  onPlay: Play;
  onChange: (patch: TaskPatch) => void;
  /** Someone who is not in the directory yet. */
  onNew: () => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const about = useId();
  const quote = quotes.get(task.lines[0] ?? -1);
  const open = task.chosen && isOpen(task);
  const due = task.due ?? '';
  const hints: ReactNode[] = [];
  if (task.due_other.length > 0)
    hints.push(
      <span key="other" className="mt-hint">
        {/* One date alone: the rest of what was said is no date ("tuần sau"). */}
        {task.due_other.length > 1 ? t('meetings.review.dates') : t('meetings.review.saidBoth', { said: task.due_said })}
        {task.due_other.map((day) => (
          <button key={day} type="button" className="btn-link" onClick={() => onChange({ due: day })}>
            {dateOf(day)}
          </button>
        ))}
      </span>,
    );
  else if (task.due_said && !task.due)
    hints.push(
      <span key="said" className="mt-hint">
        {t('meetings.review.said', { said: task.due_said })}
      </span>,
    );
  else if (!task.due_said && !task.due && !task.by_hand)
    hints.push(
      <span key="none" className="mt-hint quiet">
        {t('meetings.review.noDue')}
      </span>,
    );
  if (task.same_as !== null)
    hints.push(
      <span key="same" className="mt-hint">
        {t('meetings.review.same')}
      </span>,
    );
  return (
    <li id={rowId(task)} className={task.chosen ? 'mt-task' : 'mt-task off'}>
      <label className="mt-check">
        <input type="checkbox" checked={task.chosen} aria-label={t('meetings.review.give', { text: task.text })} onChange={(e) => onChange({ chosen: e.target.checked })} />
      </label>
      <TaskText task={task} onChange={onChange} />
      <div className="mt-one">
        <select
          className={open ? 'mt-open' : undefined}
          aria-label={t('meetings.review.person')}
          aria-describedby={about}
          value={task.member_id ?? ''}
          onChange={(e) => {
            const to = e.target.value;
            if (to === NEW) onNew();
            else onChange({ member: people.find((m) => m.id === to) ?? null });
          }}
        >
          <option value="">{t('meetings.review.nobody')}</option>
          {task.member_id !== null && !people.some((m) => m.id === task.member_id) && <option value={task.member_id}>{task.name}</option>}
          {people.map((m) => (
            <option key={m.id} value={m.id}>
              {nameAmong(m, people)}
            </option>
          ))}
          <option value={NEW}>{t('meetings.voices.add')}</option>
        </select>
        <label className={due ? 'mt-date' : 'mt-date none'}>
          {/* The field itself writes dates as the browser likes; this is the owner's way. */}
          <span aria-hidden="true">{due ? dateOf(due, phone ? formatDayMonth : formatDate) : t('meetings.review.setDue')}</span>
          <input
            type="date"
            aria-label={t('meetings.review.due')}
            min="2000-01-01"
            max="2200-12-31"
            value={due}
            onChange={(e) => {
              if (e.target.validity.valid) onChange({ due: e.target.value || null });
            }}
          />
        </label>
        {phone && <Times lines={task.lines.slice(0, 1)} quotes={quotes} onPlay={onPlay} />}
      </div>
      <button type="button" className="ibtn" aria-label={t('meetings.review.drop', { text: task.text })} title={t('meetings.review.dropShort')} onClick={() => onChange({ dropped: true })}>
        <X aria-hidden="true" />
      </button>
      <p className="mt-why" id={about}>
        {!phone && quote && <q>{quote.text}</q>}
        {!phone && <Times lines={task.lines} quotes={quotes} onPlay={onPlay} />}
        {hints}
      </p>
    </li>
  );
}

/** Approved: the task lives on the board now. */
function GivenRow({ task, quotes, onPlay }: { task: Task; quotes: Quotes; onPlay: Play }) {
  const { t } = useTranslation();
  return (
    <li className="mt-given">
      <Link to={`/tasks?card=${encodeURIComponent(task.card_id ?? '')}`}>{task.text}</Link>
      <p>
        <b>{task.name}</b>
        <span>{task.due ? t('meetings.review.until', { when: dateOf(task.due) }) : t('meetings.review.noDate')}</span>
        <Times lines={task.lines} quotes={quotes} onPlay={onPlay} />
      </p>
    </li>
  );
}
