// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// One meeting (v0.1.30): being recorded here, left in the middle, on its way to the server, being read,
// not readable, or saved with its sound.
import {
  ArrowLeft,
  CircleCheck,
  Circle,
  FolderInput,
  type LucideIcon,
  LoaderCircle,
  Mic,
  Pencil,
  Pin,
  PinOff,
  Play,
  RotateCcw,
  Square,
  Trash2,
  TriangleAlert,
  Upload as UploadIcon,
} from 'lucide-react';
import { type ChangeEvent, type ReactNode, useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useParams } from 'react-router';

import { ApiError } from '../../api';
import { PhoneHead } from '../../shell/phone/PhoneBar';
import { confirm } from '../../ui/confirm';
import { formatDate, formatDateTime } from '../../ui/datetime';
import type { SheetEntry } from '../../ui/Sheet';
import { useKept } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { audioUrl, getMeeting, type Limits, type Meeting, patchMeeting, retryMeeting, trashMeeting } from './api';
import {
  clock,
  isMoving,
  MARK_ICONS,
  megabytes,
  meetingError,
  type Place,
  PlaceTag,
  shortClock,
  SOUND_FILES,
  StatusBadge,
  useLimits,
  useProjects,
} from './common';
import { EditBox, MoveBox } from './fields';
import { currentLive, drop, finishLeft, openMic, startLive, useLive, wasLeftHere } from './live';
import { LiveView } from './LiveView';
import { Player, type PlayerHandle } from './Player';
import { isSameFile, receivedBytes, sendFile, useUpload } from './upload';

const REFRESH_MS = 3000;
/** Pieces come every 5 seconds: heard from within this time, another device is recording. */
const FRESH_MS = 20_000;

export function MeetingPage() {
  const { meetingId = '' } = useParams();
  return <OneMeeting key={meetingId} id={meetingId} />;
}

function OneMeeting({ id }: { id: string }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const navigate = useNavigate();
  const projects = useProjects();
  const limits = useLimits();
  const live = useLive();
  const upload = useUpload(id);
  /** With the time it was read: how old a meeting is follows from that, not from the clock while drawing. */
  const [read, setRead] = useState<{ meeting: Meeting; at: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [box, setBox] = useKept<'edit' | 'move' | null>('meetings.box', null);
  const meeting = read?.meeting ?? null;
  const [mine, setMine] = useState(false);
  useEffect(() => {
    let active = true;
    void wasLeftHere(id).then((left) => {
      if (active) setMine(left);
    });
    return () => {
      active = false;
    };
  }, [id]);
  const setMeeting = useCallback((next: Meeting) => setRead({ meeting: next, at: Date.now() }), []);
  const here = live?.meeting === id;
  const waiting = meeting === null || (isMoving(meeting) && !here && !upload);

  const load = useCallback(
    () =>
      getMeeting(id)
        .then((next) => {
          setMeeting(next);
          setError(null);
        })
        .catch((err: unknown) => {
          // Without a network the meeting on show stays; it is read again in a moment.
          if (err instanceof ApiError) setError(meetingError(err, t));
        }),
    [id, setMeeting, t],
  );
  const busyHere = here || upload !== null;
  useEffect(() => {
    void load();
  }, [load, busyHere]);
  useEffect(() => {
    if (!waiting) return;
    const timer = window.setInterval(() => void load(), REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [waiting, load]);

  if (!meeting)
    return (
      <Frame title={t('nav.meetings')}>
        {error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : (
          <p className="muted">{t('common.loading')}</p>
        )}
      </Frame>
    );
  if (here) return <LiveView meeting={meeting} live={live} projects={projects} onFinished={setMeeting} />;

  async function act(work: () => Promise<Meeting>) {
    setError(null);
    try {
      setMeeting(await work());
    } catch (err) {
      setError(meetingError(err, t));
    }
  }

  async function remove() {
    if (!meeting) return;
    const agreed = await confirm({
      title: t('meetings.delete.title'),
      body: t(meeting.status === 'recording' ? 'meetings.delete.recording' : 'meetings.delete.text', { days: limits.audio_days }),
      confirmLabel: t('meetings.delete.confirm'),
      tone: 'danger',
    });
    if (!agreed) return;
    try {
      await trashMeeting(id);
      if (currentLive()?.meeting === id) drop();
      void navigate('/meetings', { replace: true });
    } catch (err) {
      setError(meetingError(err, t));
    }
  }

  const keep = () => void act(() => patchMeeting(id, { keep_audio: !meeting.keep_audio }));
  const canKeep = meeting.status === 'saved' && meeting.has_audio;
  const actions: { icon: LucideIcon; label: string; onSelect: () => void; danger?: boolean }[] = [
    { icon: Pencil, label: t('meetings.menu.edit'), onSelect: () => setBox('edit') },
    { icon: FolderInput, label: t('meetings.menu.move'), onSelect: () => setBox('move') },
    { icon: Trash2, label: t('meetings.menu.delete'), onSelect: () => void remove(), danger: true },
  ];
  const menu: SheetEntry[] = [
    ...actions.slice(0, 2),
    ...(canKeep
      ? [
          {
            icon: meeting.keep_audio ? PinOff : Pin,
            label: t(meeting.keep_audio ? 'meetings.menu.unkeep' : 'meetings.menu.keep', { days: limits.audio_days }),
            onSelect: keep,
          },
        ]
      : []),
    '-',
    ...actions.slice(2),
  ];

  let body: ReactNode;
  if (meeting.status === 'recording') {
    const fresh = !mine && read !== null && read.at - Date.parse(meeting.updated_at) < FRESH_MS && meeting.duration_ms > 0;
    body = fresh ? (
      <div className="mt-card">
        <h2>{t('meetings.status.recording')}</h2>
        <p>{t('meetings.rec.elsewhere')}</p>
        <p className="mt-timer">{clock(meeting.duration_ms)}</p>
      </div>
    ) : (
      <Left meeting={meeting} limits={limits} busy={live !== null} onError={setError} onFinished={setMeeting} />
    );
  } else if (meeting.status === 'uploading') body = <Sending meeting={meeting} onSent={setMeeting} />;
  else if (meeting.status === 'processing')
    body = (
      <div className="mt-card" role="status">
        <h2>{t('meetings.proc.title')}</h2>
        <Step state="done" text={t('meetings.proc.sent')} />
        <Step state="now" text={t('meetings.proc.join')} />
        <p className="muted small">{t('meetings.proc.close')}</p>
      </div>
    );
  else if (meeting.status === 'failed')
    body = (
      <div className="mt-card">
        <h2 className="mt-bad">
          <TriangleAlert aria-hidden="true" />
          {t('meetings.failed.title')}
        </h2>
        <p>
          {t([`meetings.failed.reasons.${meeting.error ?? 'generic'}`, 'meetings.failed.reasons.generic'], { minutes: limits.max_minutes })}
        </p>
        {meeting.error !== 'expired' && meeting.error !== 'empty' && (
          <>
            <p className="muted small">{t('meetings.failed.kept')}</p>
            <div className="mt-two">
              <button type="button" onClick={() => void act(() => retryMeeting(id))}>
                <RotateCcw aria-hidden="true" />
                {t('meetings.failed.retry')}
              </button>
            </div>
          </>
        )}
      </div>
    );
  else body = <Saved meeting={meeting} onKeep={keep} />;

  return (
    <Frame
      title={meeting.title}
      place={<PlaceTag projectId={meeting.project_id} projects={projects} />}
      badge={<StatusBadge status={meeting.status} />}
      menu={menu}
      buttons={actions.map(({ icon: Icon, label, onSelect, danger }) => (
        <button key={label} type="button" className={`ibtn${danger ? ' danger' : ''}`} aria-label={label} title={label} onClick={onSelect}>
          <Icon aria-hidden="true" />
        </button>
      ))}
    >
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="mt-cols">
        <div className="mt-main">{body}</div>
        <Facts meeting={meeting} projects={projects} phone={phone} />
      </div>
      {box === 'edit' && (
        <EditBox
          meeting={meeting}
          projects={projects}
          onClose={() => setBox(null)}
          onSaved={(next) => {
            setMeeting(next);
            setBox(null);
          }}
        />
      )}
      {box === 'move' && (
        <MoveBox
          meeting={meeting}
          projects={projects}
          onClose={() => setBox(null)}
          onSaved={(next) => {
            setMeeting(next);
            setBox(null);
          }}
        />
      )}
    </Frame>
  );
}

/** The head of the page and its scrolling part. */
function Frame({
  title,
  place,
  badge,
  menu,
  buttons,
  children,
}: {
  title: string;
  place?: ReactNode;
  badge?: ReactNode;
  menu?: readonly SheetEntry[];
  buttons?: ReactNode;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const navigate = useNavigate();
  if (phone)
    return (
      <section className="mt-ph">
        <PhoneHead title={title} sub={place ?? ''} back={{ label: t('meetings.back'), onClick: () => void navigate('/meetings') }} bell={false} menu={menu} noHelp />
        <div className="mt-scroll mt-pad">{children}</div>
      </section>
    );
  return (
    <section className="page mt-page">
      <header className="mt-head">
        <Link to="/meetings" className="ibtn" aria-label={t('meetings.back')} title={t('meetings.back')}>
          <ArrowLeft aria-hidden="true" />
        </Link>
        <h2>{title}</h2>
        {place}
        {badge}
        <span className="spacer" />
        {buttons}
      </header>
      {children}
    </section>
  );
}

function Step({ state, text }: { state: 'done' | 'now' | 'next'; text: string }) {
  const Icon = state === 'done' ? CircleCheck : state === 'now' ? LoaderCircle : Circle;
  return (
    <p className={`mt-step ${state}`}>
      <Icon aria-hidden="true" />
      <span>{text}</span>
    </p>
  );
}

/** The page that recorded was closed: go on, or end with what is there. */
function Left({
  meeting,
  limits,
  busy,
  onError,
  onFinished,
}: {
  meeting: Meeting;
  limits: Limits;
  /** Another meeting is recorded in this tab. */
  busy: boolean;
  onError: (text: string | null) => void;
  onFinished: (meeting: Meeting) => void;
}) {
  const { t } = useTranslation();
  const [working, setWorking] = useState(false);
  async function run(work: () => Promise<unknown>) {
    setWorking(true);
    onError(null);
    try {
      await work();
    } catch (err) {
      onError(meetingError(err, t));
    }
    setWorking(false);
  }
  const off = working || busy;
  return (
    <div className="mt-card">
      <h2>{t('meetings.rec.left')}</h2>
      <p>{t('meetings.rec.leftText', { time: clock(meeting.duration_ms) })}</p>
      {busy && <p className="note-warn">{t('meetings.new.busy')}</p>}
      <div className="mt-two">
        <button type="button" className="secondary" disabled={off} onClick={() => void run(async () => startLive(meeting, await openMic(), limits.max_minutes))}>
          <Mic aria-hidden="true" />
          {t('meetings.rec.resume')}
        </button>
        <button
          type="button"
          disabled={off}
          onClick={() =>
            void run(async () => {
              const done = await finishLeft(meeting);
              if (done) onFinished(done);
            })
          }
        >
          <Square aria-hidden="true" />
          {t('meetings.rec.end')}
        </button>
      </div>
    </div>
  );
}

/** A file on its way, or one whose page was closed. */
function Sending({ meeting, onSent }: { meeting: Meeting; onSent: (meeting: Meeting) => void }) {
  const { t, i18n } = useTranslation();
  const upload = useUpload(meeting.id);
  const file = useRef<HTMLInputElement>(null);
  const [other, setOther] = useState(false);
  const size = (bytes: number) => megabytes(bytes, i18n.language);
  const name = meeting.file_name ?? '';

  function choose(event: ChangeEvent<HTMLInputElement>) {
    const chosen = event.target.files?.[0];
    event.target.value = '';
    if (!chosen) return;
    const same = isSameFile(meeting, chosen);
    setOther(!same);
    // What the server has now, not when this page was opened.
    if (same) void getMeeting(meeting.id).then((now) => sendFile(now, chosen)).then((done) => done && onSent(done));
  }

  if (upload && upload.error === null)
    return (
      <div className="mt-card">
        <h2>{t('meetings.up.title')}</h2>
        <progress value={upload.sent} max={upload.size} aria-label={t('meetings.up.title')} />
        <p>{t('meetings.up.progress', { sent: size(upload.sent), size: size(upload.size) })}</p>
        {upload.offline && (
          <p className="note-warn" role="status">
            {t('meetings.up.offline')}
          </p>
        )}
        <p className="muted small">{t('meetings.up.stay')}</p>
      </div>
    );
  const refused = upload?.error === 'format' ? t('meetings.errors.format') : upload?.error === 'read' ? t('meetings.errors.read') : t('meetings.errors.upload');
  return (
    <div className="mt-card">
      <h2>{t('meetings.up.left')}</h2>
      {upload?.error ? (
        <p className="error" role="alert">
          {refused}
        </p>
      ) : (
        <p>{t('meetings.up.leftText', { sent: size(receivedBytes(meeting)), size: size(meeting.file_bytes), name })}</p>
      )}
      {other && (
        <p className="error" role="alert">
          {t('meetings.up.other', { name })}
        </p>
      )}
      {upload?.error !== 'format' && (
        <div className="mt-two">
          <button type="button" onClick={() => file.current?.click()}>
            <UploadIcon aria-hidden="true" />
            {t('meetings.up.choose')}
          </button>
        </div>
      )}
      <input ref={file} type="file" hidden accept={SOUND_FILES} aria-label={t('meetings.up.choose')} onChange={choose} />
    </div>
  );
}

function Saved({ meeting, onKeep }: { meeting: Meeting; onKeep: () => void }) {
  const { t } = useTranslation();
  const player = useRef<PlayerHandle>(null);
  return (
    <>
      <div className="mt-card">
        {meeting.has_audio ? (
          <>
            <Player ref={player} src={audioUrl(meeting.id)} length={meeting.duration_ms} marks={meeting.marks} />
            <p className="mt-keep">
              <span>
                {meeting.keep_audio || meeting.audio_delete_at === null
                  ? t('meetings.saved.kept')
                  : t('meetings.saved.autoDelete', { when: formatDate(meeting.audio_delete_at) })}
              </span>
              <button type="button" className="btn-link" onClick={onKeep}>
                {t(meeting.keep_audio ? 'meetings.saved.unkeep' : 'meetings.saved.keep')}
              </button>
            </p>
          </>
        ) : (
          <p className="muted">{t('meetings.saved.deleted')}</p>
        )}
      </div>
      <div className="mt-card">
        <h2>{t('meetings.saved.marks')}</h2>
        {meeting.marks.length === 0 ? (
          <p className="muted small">{t('meetings.saved.noMarks')}</p>
        ) : (
          <ul className="mt-marked">
            {[...meeting.marks]
              .sort((a, b) => a.at_ms - b.at_ms)
              .map((mark) => {
                const Icon = MARK_ICONS[mark.kind];
                const kind = t(`meetings.marks.${mark.kind}`);
                const time = shortClock(mark.at_ms);
                return (
                  <li key={`${mark.kind}${mark.at_ms}`}>
                    <Icon aria-hidden="true" />
                    <span>{kind}</span>
                    <time>{time}</time>
                    {meeting.has_audio && (
                      <button type="button" className="ibtn" aria-label={t('meetings.saved.jump', { time, kind })} title={t('meetings.saved.jumpWord')} onClick={() => player.current?.playAt(mark.at_ms)}>
                        <Play aria-hidden="true" />
                      </button>
                    )}
                  </li>
                );
              })}
          </ul>
        )}
      </div>
    </>
  );
}

function Facts({ meeting, projects, phone }: { meeting: Meeting; projects: readonly Place[]; phone: boolean }) {
  const { t } = useTranslation();
  const people = meeting.attendees.map((a) => (a.role ? `${a.name} (${a.role})` : a.name));
  const facts: (readonly [string, ReactNode])[] = [
    [t('meetings.saved.when'), formatDateTime(meeting.started_at)],
    ...(meeting.duration_ms > 0 ? [[t('meetings.saved.length'), clock(meeting.duration_ms)] as const] : []),
    [t('meetings.saved.kind'), t(`meetings.kinds.${meeting.kind}`)],
    ...(phone ? [] : [[t('meetings.saved.place'), <PlaceTag key="place" projectId={meeting.project_id} projects={projects} />] as const]),
    [t('meetings.saved.people'), people.join(', ') || t('meetings.saved.nobody')],
    [t('meetings.saved.consent'), t('meetings.saved.consentText', { when: formatDateTime(meeting.consent_at) })],
  ];
  return (
    <div className="mt-card">
      <h2>{t('meetings.saved.info')}</h2>
      <dl className="mt-facts">
        {facts.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
