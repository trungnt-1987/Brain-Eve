// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Xác nhận người nói" (v0.1.30, EVE-170): who each voice of a meeting is. Eve offers a name only when
// the recording gives a reason for it, and never fills it in by itself. On a phone every voice is one row
// that opens a sheet with the people.
import { Check, ChevronRight, Pause, Play, UserPlus } from 'lucide-react';
import { type ReactNode, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { KeptDetails } from '../../ui/KeptDetails';
import { useKept } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { audioUrl, confirmVoices, listMembers, type Meeting, type Member, putVoice, type Voice, type VoiceState, type Words } from './api';
import { meetingError, type Place, shortClock } from './common';
import { FormBox, MemberBox } from './MemberBox';
import { Frame, type Head } from './MeetingParts';

/** Someone who spoke for less than this need not be named. */
const BRIEF_MS = 10_000;
const ADD = 'add';

type Choice = { state: VoiceState; member: { id: string; name: string } | null };
type Choose = (voice: Voice, choice: Choice) => void;

/** One hidden player for all the samples: the next one stops the one before. */
function useSamples(meeting: Meeting) {
  const audio = useRef<HTMLAudioElement>(null);
  const until = useRef(0);
  const [playing, setPlaying] = useState<number | null>(null);
  function toggle(voice: number, start: number, end: number) {
    const el = audio.current;
    if (!el) return;
    if (playing === voice) {
      el.pause();
      return;
    }
    until.current = end / 1000;
    el.currentTime = start / 1000;
    setPlaying(voice);
    el.play().catch(() => setPlaying(null));
  }
  const sound = meeting.has_audio && (
    <audio
      ref={audio}
      src={audioUrl(meeting.id)}
      preload="metadata"
      onPause={() => setPlaying(null)}
      onTimeUpdate={(e) => {
        if (e.currentTarget.currentTime >= until.current) e.currentTarget.pause();
      }}
    />
  );
  return { playing, toggle, sound };
}

export function Voices({
  head,
  meeting,
  words,
  projects,
  onVoice,
  onDone,
}: {
  head: Head;
  meeting: Meeting;
  words: Words;
  projects: readonly Place[];
  /** A voice was changed: shown at once, before the server answers. */
  onVoice: (voice: Voice) => void;
  /** All named (or, for a meeting confirmed before, the changes are done). */
  onDone: (meeting: Meeting | null) => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [members, setMembers] = useState<readonly Member[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useKept<number | null>('meetings.voice', null);
  /** The voice someone new is added for. */
  const [adding, setAdding] = useKept<number | null>('meetings.voice.adding', null);
  const { playing, toggle, sound } = useSamples(meeting);
  useEffect(() => {
    let active = true;
    listMembers()
      .then((rows) => {
        if (active) setMembers(rows);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  /** Those who took part first, then the people of the project, then everybody else. */
  const people = useMemo(() => {
    const there = new Set(meeting.attendees.map((a) => a.member_id));
    const rank = (m: Member) => (there.has(m.id) ? 0 : meeting.project_id !== null && m.project_ids.includes(meeting.project_id) ? 1 : 2);
    return [...members].sort((a, b) => rank(a) - rank(b));
  }, [members, meeting.attendees, meeting.project_id]);
  const lines = useMemo(() => new Map(words.lines.map((line) => [line.id, line])), [words.lines]);
  // The order never changes under the finger: who spoke most stands first.
  const voices = [...words.voices].sort((a, b) => b.talk_ms - a.talk_ms || a.number - b.number);
  const isBrief = (v: Voice) => v.talk_ms < BRIEF_MS && v.guess_member_id === null && v.state !== '';
  const [briefFirst] = useState(() => new Set(words.voices.filter(isBrief).map((v) => v.number)));
  const main = voices.filter((v) => !briefFirst.has(v.number));
  const brief = voices.filter((v) => briefFirst.has(v.number));
  const left = voices.filter((v) => v.state === '').length;
  const named = new Set(voices.flatMap((v) => (v.state === 'member' ? [v.member_id ?? v.name] : v.state === 'guest' ? [String(v.number)] : [])));
  const nameOf = (v: Voice) =>
    v.state === 'member' ? v.name : v.state === 'guest' ? t('meetings.voices.guest') : v.state === 'unknown' ? t('meetings.voices.unknown') : '';

  const choose: Choose = (voice, { state, member }) => {
    setError(null);
    onVoice({ ...voice, state, member_id: member?.id ?? null, name: member?.name ?? '' });
    putVoice(meeting.id, voice.number, state, member?.id ?? null).catch((err: unknown) => {
      onVoice(voice);
      setError(meetingError(err, t));
    });
  };

  async function finish() {
    if (meeting.status === 'text') {
      onDone(null);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      onDone(await confirmVoices(meeting.id));
    } catch (err) {
      setError(meetingError(err, t));
      setBusy(false);
    }
  }

  const part = (voice: Voice): RowProps => {
    const line = voice.sample === null ? undefined : lines.get(voice.sample);
    const other = voice.alike === null ? undefined : words.voices.find((v) => v.number === voice.alike);
    const guess = people.find((m) => m.id === voice.guess_member_id);
    const why = voice.guess_introduced ? t('meetings.voices.introduced') : t('meetings.voices.answered', { count: voice.guess_answered });
    const label = playing === voice.number ? t('meetings.voices.stop') : t('meetings.voices.play', { number: voice.number });
    return {
      voice,
      name: nameOf(voice),
      quote: line?.text ?? '',
      guess: voice.state === '' && guess ? { member: guess, why } : null,
      same: voice.state === '' && other ? { name: (other.state === 'member' && other.name) || t('meetings.voices.name', { number: other.number }), voice: other } : null,
      hear: meeting.has_audio && line && (
        <button type="button" className="ibtn mt-hear" aria-label={label} title={label} onClick={() => toggle(voice.number, line.start_ms, line.end_ms)}>
          {playing === voice.number ? <Pause aria-hidden="true" /> : <Play aria-hidden="true" />}
        </button>
      ),
    };
  };

  const rows = (some: readonly Voice[]) => (
    <ul className="mt-list">
      {some.map((voice) => {
        const props = part(voice);
        return phone ? (
          <PhoneRow key={voice.number} {...props} onOpen={() => setOpen(voice.number)} />
        ) : (
          <DeskRow key={voice.number} {...props} people={people} fixed={meeting.status === 'text'} choose={choose} onAdd={() => setAdding(voice.number)} />
        );
      })}
    </ul>
  );
  const asked = phone ? words.voices.find((v) => v.number === open) : undefined;
  const addFor = words.voices.find((v) => v.number === adding);

  return (
    <Frame
      {...head}
      title={t('meetings.voices.title')}
      badge={<span className="muted">{meeting.title}</span>}
      flush
      foot={
        <div className="mt-count">
          <p role="status" className={left > 0 ? 'mt-left' : undefined}>
            {left > 0 ? t('meetings.voices.left', { count: left }) : t('meetings.voices.ready', { count: named.size })}
          </p>
          <button type="button" disabled={left > 0 || busy} onClick={() => void finish()}>
            <Check aria-hidden="true" />
            {t(meeting.status === 'text' ? 'meetings.voices.done' : phone ? 'meetings.voices.confirmShort' : 'meetings.voices.confirm')}
          </button>
        </div>
      }
    >
      {!phone && <p className="muted mt-intro">{t('meetings.voices.intro')}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {sound}
      {rows(main)}
      {brief.length > 0 && (
        <div className="mt-brief">
          <KeptDetails name="meetings.brief" summary={t('meetings.voices.brief', { count: brief.length })}>
            <p className="muted small">{t('meetings.voices.briefNote')}</p>
            {rows(brief)}
          </KeptDetails>
        </div>
      )}
      {asked && adding === null && (
        <VoiceSheet
          {...part(asked)}
          people={people}
          onClose={() => setOpen(null)}
          onAdd={() => setAdding(asked.number)}
          choose={(voice, choice) => {
            setOpen(null);
            choose(voice, choice);
          }}
        />
      )}
      {addFor && (
        <MemberBox
          member={null}
          projects={projects}
          onClose={() => setAdding(null)}
          onSaved={(member) => {
            setAdding(null);
            setOpen(null);
            if (!member) return;
            setMembers((all) => [...all, member]);
            choose(addFor, { state: 'member', member });
          }}
        />
      )}
    </Frame>
  );
}

interface RowProps {
  voice: Voice;
  /** "" while undecided. */
  name: string;
  quote: string;
  guess: { member: Member; why: string } | null;
  same: { name: string; voice: Voice } | null;
  hear: ReactNode;
}

function useTalk(voice: Voice): string {
  const { t } = useTranslation();
  return t('meetings.voices.talk', { time: shortClock(Math.max(1000, voice.talk_ms)) });
}

function DeskRow({
  voice,
  quote,
  guess,
  same,
  hear,
  people,
  fixed,
  choose,
  onAdd,
}: RowProps & {
  people: readonly Member[];
  /** Confirmed before: a voice cannot go back to having no name. */
  fixed: boolean;
  choose: Choose;
  onAdd: () => void;
}) {
  const { t } = useTranslation();
  const talk = useTalk(voice);
  const value = voice.state === 'member' ? (voice.member_id ?? '') : voice.state;
  const gone = voice.state === 'member' && !people.some((m) => m.id === voice.member_id);
  const merge = same?.voice.state === 'member' && same.voice.member_id !== null ? { id: same.voice.member_id, name: same.voice.name } : null;
  return (
    <li className="mt-voice">
      {hear || <span />}
      <div className="mt-said">
        <b>{t('meetings.voices.name', { number: voice.number })}</b> <small>{talk}</small>
        <q>{quote}</q>
      </div>
      <select
        className={value === '' ? 'mt-open' : undefined}
        aria-label={t('meetings.voices.who', { number: voice.number })}
        value={value}
        onChange={(e) => {
          const to = e.target.value;
          if (to === ADD) onAdd();
          else if (to === '' || to === 'guest' || to === 'unknown') choose(voice, { state: to, member: null });
          else choose(voice, { state: 'member', member: people.find((m) => m.id === to) ?? null });
        }}
      >
        {!fixed && <option value="">{t('meetings.voices.choose')}</option>}
        {gone && <option value={value}>{voice.name}</option>}
        {people.map((m) => (
          <option key={m.id} value={m.id}>
            {m.name}
          </option>
        ))}
        <option value="guest">{t('meetings.voices.guestLong')}</option>
        <option value="unknown">{t('meetings.voices.unknown')}</option>
        <option value={ADD}>{t('meetings.voices.add')}</option>
      </select>
      {guess ? (
        <p className="mt-offer">
          <span>
            {t('meetings.voices.suggest', { name: guess.member.name })}, {guess.why}
          </span>
          <button type="button" className="secondary" onClick={() => choose(voice, { state: 'member', member: guess.member })}>
            <Check aria-hidden="true" />
            {t('meetings.voices.accept', { name: guess.member.name })}
          </button>
        </p>
      ) : (
        same && (
          <p className="mt-offer">
            <span>{t('meetings.voices.alike', { name: same.name })}</span>
            {merge && (
              <button type="button" className="secondary" onClick={() => choose(voice, { state: 'member', member: merge })}>
                {t('meetings.voices.merge', { name: merge.name })}
              </button>
            )}
          </p>
        )
      )}
    </li>
  );
}

function PhoneRow({ voice, name, quote, guess, same, hear, onOpen }: RowProps & { onOpen: () => void }) {
  const { t } = useTranslation();
  const talk = useTalk(voice);
  const hint = guess ? t('meetings.voices.suggest', { name: guess.member.name }) : same ? t('meetings.voices.alike', { name: same.name }) : talk;
  return (
    <li className="mt-voice">
      {hear || <span />}
      <button type="button" className="mt-ask" aria-haspopup="dialog" onClick={onOpen}>
        <span className="visually-hidden">{t('meetings.voices.name', { number: voice.number })}: </span>
        <b className={name ? undefined : 'mt-left'}>{name || t('meetings.voices.chooseLong')}</b>
        <small>{hint}</small>
        <q>{quote}</q>
        <ChevronRight aria-hidden="true" />
      </button>
    </li>
  );
}

function VoiceSheet({
  voice,
  quote,
  guess,
  same,
  hear,
  people,
  choose,
  onAdd,
  onClose,
}: RowProps & { people: readonly Member[]; choose: Choose; onAdd: () => void; onClose: () => void }) {
  const { t } = useTranslation();
  const talk = useTalk(voice);
  // The one Eve would guess, then whoever this voice may still be.
  const likely = guess?.member.id ?? (same?.voice.state === 'member' ? same.voice.member_id : null);
  const first = [...people].sort((a, b) => Number(b.id === likely) - Number(a.id === likely));
  const note = [talk, guess?.why ?? (same ? t('meetings.voices.alike', { name: same.name }) : '')].filter(Boolean).join(', ');
  return (
    <FormBox title={t('meetings.voices.ask', { number: voice.number })} onClose={onClose}>
      <div className="ph-form">
        <div className="mt-asked">
          {hear}
          <p>
            “{quote}”<small>{note}</small>
          </p>
        </div>
        <div className="mt-people">
          {first.map((m) => (
            <button key={m.id} type="button" aria-pressed={voice.member_id === m.id} onClick={() => choose(voice, { state: 'member', member: m })}>
              <b>{m.name}</b>
              <small>{m.id === guess?.member.id ? t('meetings.voices.suggested') : m.role}</small>
            </button>
          ))}
          <button type="button" aria-pressed={voice.state === 'guest'} onClick={() => choose(voice, { state: 'guest', member: null })}>
            <b>{t('meetings.voices.guest')}</b>
          </button>
          <button type="button" aria-pressed={voice.state === 'unknown'} onClick={() => choose(voice, { state: 'unknown', member: null })}>
            <b>{t('meetings.voices.unknown')}</b>
          </button>
        </div>
        <button type="button" className="secondary mt-wide" aria-haspopup="dialog" onClick={onAdd}>
          <UserPlus aria-hidden="true" />
          {t('meetings.voices.add')}
        </button>
      </div>
    </FormBox>
  );
}
