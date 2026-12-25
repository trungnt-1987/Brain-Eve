// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Lời họp" (v0.1.30, EVE-170): what was said, line by line, together with the sound. Pressing a time
// plays from there, the line being heard is lit, and every line can be corrected or copied.
import { Copy, NotebookText, Pencil, Play, RotateCcw } from 'lucide-react';
import { type FormEvent, memo, type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';

import { confirm } from '../../ui/confirm';
import { PhoneTabs } from '../../ui/phoneKit';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { audioUrl, type Line, listenMeeting, type MarkKind, type Meeting, putLine, type Words } from './api';
import { isNamed, MARK_ICONS, meetingError, type Place, shortClock } from './common';
import { forgetDraft, hasDraft, useDraft } from './drafts';
import { FormBox } from './MemberBox';
import { Facts, Frame, type Head, KeepLine, Marked } from './MeetingParts';
import { keepLabel, MinutesBody, MinutesFoot, useMinutes } from './Minutes';
import { Player, type PlayerHandle } from './Player';
import { NoReview, type Quote, ReviewBody, ReviewFoot } from './Review';
import { useReview } from './useReview';

/** ``content`` is what Eve found in the words; the facts have a tab of their own on a phone. */
type Tab = 'content' | 'words' | 'minutes' | 'info';
const LABELS: Record<Tab, string> = { content: 'meetings.review.tab', words: 'meetings.words.tab', minutes: 'meetings.paper.tab', info: 'meetings.words.info' };

/** The last line that had begun by then. */
function lineAt(lines: readonly Line[], ms: number): Line | undefined {
  let low = 0;
  let high = lines.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if ((lines[middle]?.start_ms ?? 0) <= ms) low = middle + 1;
    else high = middle;
  }
  return lines[low - 1];
}

export function Transcript({
  head,
  meeting,
  words,
  projects,
  onLine,
  onKeep,
  onVoices,
  onChanged,
  onAgain,
  onSend,
}: {
  head: Head;
  meeting: Meeting;
  words: Words;
  projects: readonly Place[];
  onLine: (line: Line) => void;
  onKeep: () => void;
  /** Go and name the voices. */
  onVoices: () => void;
  onChanged: (meeting: Meeting) => void;
  /** Have the draft written anew, after asking. */
  onAgain: () => void;
  /** Go and send the minutes. */
  onSend: () => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [params, setParams] = useSearchParams();
  const named = isNamed(meeting);
  const written = meeting.status === 'draft' || meeting.status === 'approved';
  const tabs: Tab[] = [...(named ? (['content'] as const) : []), 'words', ...(written ? (['minutes'] as const) : []), ...(phone ? (['info'] as const) : [])];
  const tab = tabs.find((id) => id === params.get('tab')) ?? tabs[0];
  const desk = useReview(meeting, onChanged);
  const minutes = useMinutes(meeting, tab === 'minutes');
  const player = useRef<PlayerHandle>(null);
  const [hot, setHot] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { lines, voices, missing } = words;
  const open = voices.filter((v) => v.state === '').length;

  const names = useMemo(
    () =>
      new Map(
        voices.map((v) => [
          v.number,
          v.state === 'member' ? v.name : v.state === 'guest' ? t('meetings.voices.guest') : v.state === 'unknown' ? '' : t('meetings.voices.name', { number: v.number }),
        ]),
      ),
    [voices, t],
  );
  const marks = useMemo(() => {
    const at = new Map<number, MarkKind[]>();
    for (const mark of meeting.marks) {
      const line = lineAt(lines, mark.at_ms) ?? lines[0];
      if (line) at.set(line.id, [...(at.get(line.id) ?? []), mark.kind]);
    }
    return at;
  }, [lines, meeting.marks]);

  const quotes = useMemo(
    () =>
      new Map<number, Quote>(
        lines.map((l) => [l.id, { ms: l.start_ms, who: (l.voice !== null && names.get(l.voice)) || t('meetings.words.nobody'), text: l.text }]),
      ),
    [lines, names, t],
  );

  const play = useCallback((ms: number) => player.current?.playAt(ms), []);
  const heard = useCallback(
    (ms: number) => {
      setHot((ms > 0 && lineAt(lines, ms)?.id) || null);
    },
    [lines],
  );

  // The text goes along with the sound, but only while the line before is in sight: someone who scrolled
  // away to read stays where they are.
  const list = useRef<HTMLOListElement>(null);
  const last = useRef<number | null>(null);
  useEffect(() => {
    const row = (id: number | null) => (id === null ? null : list.current?.querySelector(`[data-line="${id}"]`));
    const from = row(last.current)?.getBoundingClientRect();
    last.current = hot;
    if (from && from.bottom > 0 && from.top < window.innerHeight) row(hot)?.scrollIntoView({ block: 'nearest' });
  }, [hot]);

  async function again() {
    if (written) {
      const agreed = await confirm({
        title: t('meetings.words.gapTitle'),
        body: t('meetings.words.gapText'),
        confirmLabel: t('meetings.words.againConfirm'),
        tone: 'danger',
      });
      if (!agreed) return;
    }
    setError(null);
    try {
      onChanged(await listenMeeting(meeting.id, true));
    } catch (err) {
      setError(meetingError(err, t));
    }
  }

  const sound = meeting.has_audio && (
    <Player ref={player} src={audioUrl(meeting.id)} length={meeting.duration_ms} marks={meeting.marks} onTime={heard} />
  );
  const gaps = missing.map(([from, to]) => ({ from, to, before: lines.find((l) => l.start_ms >= from)?.id ?? null }));
  const gapRows = (before: number | null) =>
    gaps
      .filter((g) => g.before === before)
      .map((g) => (
        <li key={`gap${g.from}`} className="mt-gap">
          <span>{t('meetings.words.missing', { from: shortClock(g.from), to: shortClock(g.to) })}</span>
          {/* Approved, its tasks were given from these words. */}
          {meeting.has_audio && meeting.status !== 'approved' && meeting.status !== 'reading' && (
            <button type="button" className="secondary" onClick={() => void again()}>
              <RotateCcw aria-hidden="true" />
              {t('meetings.words.again')}
            </button>
          )}
        </li>
      ));

  const text = (
    <>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {open > 0 && (
        <p className="note-warn mt-offer">
          <span>{t('meetings.voices.left', { count: open })}</span>
          <button type="button" className="secondary" onClick={onVoices}>
            {t('meetings.voices.title')}
          </button>
        </p>
      )}
      <ol className="mt-lines" ref={list}>
        {lines.map((line) => (
          <LineRow
            key={line.id}
            line={line}
            name={line.voice === null ? '' : (names.get(line.voice) ?? '')}
            marks={marks.get(line.id)}
            hot={line.id === hot}
            before={gaps.length > 0 ? gapRows(line.id) : undefined}
            meetingId={meeting.id}
            onPlay={meeting.has_audio ? play : undefined}
            onSaved={onLine}
          />
        ))}
        {gapRows(null)}
      </ol>
    </>
  );

  const content = named && (
    <div hidden={tab !== 'content'}>
      {written ? (
        <ReviewBody
          meeting={meeting}
          projects={projects}
          desk={desk}
          quotes={quotes}
          onPlay={meeting.has_audio ? play : undefined}
          onChanged={onChanged}
          onAgain={onAgain}
        />
      ) : (
        <NoReview meeting={meeting} desk={desk} />
      )}
    </div>
  );
  const go = (id: Tab) => setParams((now) => withTab(now, id), { replace: true });
  const label = (id: Tab) => t(LABELS[id]);
  const paper = tab === 'minutes' && <MinutesBody meeting={meeting} desk={minutes} onSend={onSend} />;
  let foot: ReactNode;
  if (tab === 'content' && desk.review) foot = <ReviewFoot meeting={meeting} projects={projects} desk={desk} onMinutes={() => go('minutes')} />;
  else if (phone && paper && minutes.minutes) foot = <MinutesFoot meeting={meeting} desk={minutes} onSend={onSend} />;

  if (phone) {
    const keepNote =
      paper && minutes.minutes && meeting.status === 'approved'
        ? [{ icon: NotebookText, label: t(keepLabel(minutes.minutes)), onSelect: () => void minutes.keep() }]
        : [];
    return (
      <Frame
        {...head}
        menu={[...keepNote, ...(head.menu ?? [])]}
        foot={foot}
        under={
          <>
            <PhoneTabs<Tab> label={meeting.title} value={tab ?? 'words'} onChange={go} tabs={tabs.map((id) => ({ id, label: label(id) }))} />
            {sound && <div className="mt-pin" hidden={tab === 'minutes'}>{sound}</div>}
          </>
        }
      >
        {/* They all stay: coming back finds the words where they were left. */}
        {content}
        <div hidden={tab !== 'words'}>{text}</div>
        {paper}
        {tab === 'info' && (
          <>
            <KeepLine meeting={meeting} onKeep={onKeep} />
            <Marked meeting={meeting} onPlay={meeting.has_audio ? play : undefined} />
            <Facts meeting={meeting} projects={projects} />
          </>
        )}
      </Frame>
    );
  }
  return (
    <Frame {...head} foot={foot}>
      {named && (
        <div className="tabs" role="tablist" aria-label={meeting.title}>
          {tabs.map((id) => (
            <button key={id} type="button" role="tab" aria-selected={tab === id} className={tab === id ? 'on' : undefined} onClick={() => go(id)}>
              {label(id)}
            </button>
          ))}
        </div>
      )}
      {paper}
      <div className={tab === 'words' ? 'mt-cols' : 'mt-main'} hidden={tab === 'minutes'}>
        <div className="mt-main">
          {sound && <div className="mt-card mt-pin">{sound}</div>}
          {content}
          <div className="mt-card" hidden={tab !== 'words'}>
            {text}
          </div>
        </div>
        {tab === 'words' && (
          <div className="mt-main">
            <Marked meeting={meeting} onPlay={meeting.has_audio ? play : undefined} />
            <Facts meeting={meeting} projects={projects} />
            <div className="mt-card">
              <KeepLine meeting={meeting} onKeep={onKeep} />
            </div>
          </div>
        )}
      </div>
    </Frame>
  );
}

function withTab(now: URLSearchParams, tab: Tab): URLSearchParams {
  const next = new URLSearchParams(now);
  next.set('tab', tab);
  return next;
}

interface LineProps {
  line: Line;
  /** "" when nobody knows who spoke. */
  name: string;
  marks: readonly MarkKind[] | undefined;
  /** Being played now. */
  hot: boolean;
  before: ReactNode;
  meetingId: string;
  onPlay: ((ms: number) => void) | undefined;
  onSaved: (line: Line) => void;
}

// A meeting of three hours has more than a thousand of these, and the sound moves on every second.
const LineRow = memo(function LineRow({ line, name, marks, hot, before, meetingId, onPlay, onSaved }: LineProps) {
  const { t } = useTranslation();
  const phone = usePhone();
  const key = `meetings.line.${line.id}`;
  const [editing, setEditing] = useKept(key, () => hasDraft(key));
  const close = () => {
    forgetDraft(key);
    setEditing(false);
  };
  const [copied, copy] = useCopy(line.text);
  const time = shortClock(line.start_ms);
  const editLabel = t('meetings.words.edit', { time });
  const form = editing && <LineForm line={line} meetingId={meetingId} onPlay={onPlay} onClose={close} onSaved={onSaved} />;
  return (
    <>
      {before}
      <li className={hot ? 'mt-line hot' : 'mt-line'} data-line={line.id} aria-current={hot ? 'true' : undefined}>
        {onPlay ? (
          <button type="button" className="mt-time" aria-label={t('meetings.words.playAt', { time })} onClick={() => onPlay(line.start_ms)}>
            {time}
          </button>
        ) : (
          <time className="mt-time">{time}</time>
        )}
        <div className="mt-said">
          <b className={name ? undefined : 'mt-nobody'}>{name || t('meetings.words.nobody')}</b>
          {marks?.map((kind, k) => {
            const Icon = MARK_ICONS[kind];
            return (
              <span key={`${kind}${k}`} className="mt-mark">
                <Icon aria-hidden="true" />
                {t(`meetings.marks.${kind}`)}
              </span>
            );
          })}
          {line.edited && <small>{t('meetings.words.edited')}</small>}
          {form && !phone ? (
            form
          ) : phone ? (
            <button type="button" className="mt-text" aria-haspopup="dialog" onClick={() => setEditing(true)}>
              {line.text}
            </button>
          ) : (
            <p>{line.text}</p>
          )}
        </div>
        {!phone && !editing && (
          <span className="mt-tools">
            <button type="button" className="ibtn" aria-label={editLabel} title={editLabel} onClick={() => setEditing(true)}>
              <Pencil aria-hidden="true" />
            </button>
            <button type="button" className="ibtn" aria-label={t('meetings.words.copy')} title={t(copied ? 'meetings.words.copied' : 'meetings.words.copy')} onClick={copy}>
              <Copy aria-hidden="true" />
            </button>
            {copied && (
              <small role="status" className="mt-copied">
                {t('meetings.words.copied')}
              </small>
            )}
          </span>
        )}
        {phone && form && (
          <FormBox title={t('meetings.words.editTitle')} onClose={close}>
            {form}
          </FormBox>
        )}
      </li>
    </>
  );
});

function useCopy(text: string): [boolean, () => void] {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), 2000);
    return () => window.clearTimeout(timer);
  }, [copied]);
  const copy = () => {
    // Refused by the browser (no https): the text can still be selected.
    void Promise.resolve()
      .then(() => navigator.clipboard.writeText(text))
      .then(() => setCopied(true))
      .catch(() => undefined);
  };
  return [copied, copy];
}

function LineForm({ line, meetingId, onPlay, onClose, onSaved }: Pick<LineProps, 'line' | 'meetingId' | 'onPlay' | 'onSaved'> & { onClose: () => void }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const key = `meetings.line.${line.id}`;
  const [text, setText] = useDraft(`${key}.text`, line.text);
  const [error, setError] = useKeptNote<string | null>(`${key}.error`, null);
  const [busy, setBusy] = useState(false);
  const [copied, copy] = useCopy(text);

  async function save(event?: FormEvent) {
    event?.preventDefault();
    const next = text.trim().replace(/\s+/g, ' ');
    if (!next || busy) return;
    if (next === line.text) {
      onClose();
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await putLine(meetingId, line.id, next);
      onSaved({ ...line, text: next, edited: true });
      onClose();
    } catch (err) {
      setError(meetingError(err, t));
      setBusy(false);
    }
  }

  return (
    <form className={phone ? 'ph-form' : 'mt-edit'} onSubmit={(e) => void save(e)}>
      {phone && onPlay && (
        <button type="button" className="secondary" onClick={() => onPlay(line.start_ms)}>
          <Play aria-hidden="true" />
          {t('meetings.words.playAt', { time: shortClock(line.start_ms) })}
        </button>
      )}
      <textarea
        required
        autoFocus
        maxLength={5000}
        rows={3}
        aria-label={t('meetings.words.text')}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (phone || e.nativeEvent.isComposing) return;
          if (e.key === 'Escape') onClose();
          if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            e.currentTarget.form?.requestSubmit();
          }
        }}
      />
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="mt-form-end">
        {phone && (
          <button type="button" className="secondary" onClick={copy}>
            <Copy aria-hidden="true" />
            {t(copied ? 'meetings.words.copied' : 'meetings.words.copy')}
          </button>
        )}
        <span className="spacer" />
        <button type="button" className="secondary" onClick={onClose}>
          {t('common.cancel')}
        </button>
        <button type="submit" disabled={busy || !text.trim()}>
          {t('meetings.save')}
        </button>
      </div>
    </form>
  );
}
