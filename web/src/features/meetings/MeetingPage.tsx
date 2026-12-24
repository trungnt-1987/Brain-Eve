// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// One meeting (v0.1.30): being recorded here, left in the middle, on its way to the server, being read,
// not readable, saved with its sound, being turned into words, or with its words.
import {
  FileText,
  FolderInput,
  ListRestart,
  type LucideIcon,
  Mic,
  Pencil,
  Pin,
  PinOff,
  RotateCcw,
  Square,
  Trash2,
  TriangleAlert,
  Upload as UploadIcon,
  UsersRound,
} from 'lucide-react';
import { type ChangeEvent, type ReactNode, useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useLocation, useNavigate, useParams, useSearchParams } from 'react-router';

import { ApiError } from '../../api';
import { confirm } from '../../ui/confirm';
import type { SheetEntry } from '../../ui/Sheet';
import { useKept } from '../../ui/useKept';
import {
  audioUrl,
  getMeeting,
  getWords,
  type Limits,
  type Line,
  listenMeeting,
  type Meeting,
  patchMeeting,
  readMeeting,
  retryMeeting,
  trashMeeting,
  type Voice,
  type Words,
} from './api';
import {
  clock,
  isMoving,
  isNamed,
  megabytes,
  meetingError,
  PlaceTag,
  SOUND_FILES,
  StatusBadge,
  useLimits,
  useProjects,
} from './common';
import { EditBox, MoveBox } from './fields';
import { currentLive, drop, finishLeft, isGone, lookAgain, openMic, startLive, useLive, type Where, whereIs } from './live';
import { Listening, NoWords } from './Listening';
import { LiveView } from './LiveView';
import { Facts, Frame, type Head, KeepLine, Marked, Step } from './MeetingParts';
import { Player, type PlayerHandle } from './Player';
import { SendView } from './SendView';
import { Transcript } from './Transcript';
import { UnsentCard, useUnsent } from './Unsent';
import { isSameFile, receivedBytes, sendFile, useUpload } from './upload';
import { Voices } from './Voices';

const REFRESH_MS = 3000;
/** While the listening waits for its turn, which can take hours. */
const WAITING_MS = 30_000;
/** Pieces come every 5 seconds: heard from within this time, another device is recording. */
const FRESH_MS = 20_000;
/** Reading these files again finds the same. */
/** What the address of a meeting ends with. */
const ID = /^[0-9a-f]{32}$/;
const FOR_GOOD = ['expired', 'empty', 'unreadable', 'no_audio', 'too_long'];

export function MeetingPage() {
  const { meetingId = '' } = useParams();
  return <OneMeeting key={meetingId} id={meetingId} />;
}

function OneMeeting({ id }: { id: string }) {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const projects = useProjects();
  const limits = useLimits();
  const live = useLive();
  const upload = useUpload(id);
  /** With the time it was read: how old a meeting is follows from that, not from the clock while drawing. */
  const [read, setRead] = useState<{ meeting: Meeting; at: number } | null>(null);
  /** Why the last thing that was pressed did not work, and why the meeting could not be read. */
  const [failed, setFailed] = useState<{ text: string; status: string | undefined } | null>(null);
  const [unread, setUnread] = useState<string | null>(null);
  const [box, setBox] = useKept<'edit' | 'move' | null>('meetings.box', null);
  const meeting = read?.meeting ?? null;
  /** It is about the meeting as it was then: ended from another page, that press no longer matters. */
  const error = (failed && failed.status === meeting?.status ? failed.text : null) ?? unread;
  const setError = (text: string | null) => setFailed(text === null ? null : { text, status: meeting?.status });
  const spoken = meeting !== null && (meeting.status === 'voices' || isNamed(meeting));
  /** With the state it was read in: heard again, the words are other ones. */
  const [words, setWords] = useState<Words | null>(null);
  const [where, setWhere] = useState<Where>('unknown');
  const location = useLocation();
  const setMeeting = useCallback((next: Meeting) => setRead({ meeting: next, at: Date.now() }), []);
  const here = live?.meeting === id;
  const every = meeting?.wait_until ? WAITING_MS : REFRESH_MS;
  const waiting = meeting === null || (isMoving(meeting) && !here && !upload);

  /** Deleted, or never there: sound of it that this browser still holds is offered all the same. */
  const [gone, setGone] = useState(false);
  const load = useCallback(
    () =>
      Promise.all([getMeeting(id), whereIs(id)])
        .then(([next, now]) => {
          setMeeting(next);
          setWhere(now);
          setUnread(null);
        })
        .catch((err: unknown) => {
          // Without a network the meeting on show stays; it is read again in a moment.
          if (!(err instanceof ApiError)) return;
          setUnread(ID.test(id) ? meetingError(err, t) : t('meetings.errors.not_found'));
          if (!isGone(err)) return;
          if (currentLive()?.meeting === id) void lookAgain();
          void whereIs(id).then((now) => setGone(now !== 'tab'));
        }),
    [id, setMeeting, t],
  );
  const [unsent, dropUnsent] = useUnsent(id, (!here || live.over) && (meeting === null ? gone : meeting.source === 'record' && meeting.status !== 'recording' && where !== 'tab'));
  const busyHere = here || upload !== null;
  useEffect(() => {
    void load();
  }, [load, busyHere]);
  useEffect(() => {
    if (!waiting) return;
    const timer = window.setInterval(() => void load(), every);
    return () => window.clearInterval(timer);
  }, [waiting, every, load]);

  useEffect(() => {
    if (!spoken) return;
    let active = true;
    getWords(id)
      .then((next) => {
        if (active) setWords(next);
      })
      .catch((err: unknown) => {
        if (active) setUnread(meetingError(err, t));
      });
    return () => {
      active = false;
      setWords(null);
    };
  }, [id, spoken, t]);
  const onVoice = useCallback(
    (voice: Voice) => setWords((now) => now && { ...now, voices: now.voices.map((v) => (v.number === voice.number ? voice : v)) }),
    [],
  );
  const onLine = useCallback(
    (line: Line) => setWords((now) => now && { ...now, lines: now.lines.map((l) => (l.id === line.id ? line : l)) }),
    [],
  );

  /** Without a database in the browser the recording of this tab alone holds it. */
  const left = unsent ?? (here ? live.unsent : null);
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
        {left && (
          <UnsentCard
            unsent={left}
            onDrop={() => {
              dropUnsent();
              if (here) drop();
            }}
          />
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
      body: t(meeting.status === 'recording' ? 'meetings.delete.recording' : 'meetings.delete.text', { days: limits.trash_days }),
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

  async function hearAgain() {
    const agreed = await confirm({
      title: t('meetings.words.againTitle'),
      body: t(meeting?.status === 'draft' ? 'meetings.words.againDraft' : 'meetings.words.againText'),
      confirmLabel: t('meetings.words.againConfirm'),
      tone: 'danger',
    });
    if (!agreed) return;
    await act(() => listenMeeting(id));
    setParams({}, { replace: true }); // the new voices have to be named first
  }

  async function writeAgain() {
    const agreed = await confirm({
      title: t('meetings.review.againTitle'),
      body: t('meetings.review.againText'),
      confirmLabel: t('meetings.review.again'),
      tone: 'danger',
    });
    if (!agreed) return;
    await act(() => readMeeting(id));
    show();
  }

  /** Naming the voices comes first; the words can be read before that and the names changed after it. */
  const view = !spoken ? null : (params.get('view') ?? (meeting.status === 'voices' ? 'voices' : 'words')) === 'voices' ? 'voices' : 'words';
  /** Without a tab the meeting opens at its first one. */
  const show = (next?: { view: 'voices' | 'words'; tab?: 'words' | 'minutes' }) => setParams(next ?? {}, { replace: true });
  /** A step of its own: Back leads from there to the minutes. */
  const openSend = () => setParams({ view: 'send' }, { state: { fromPaper: true } });
  const closeSend = () => {
    if ((location.state as { fromPaper?: boolean } | null)?.fromPaper) void navigate(-1);
    else show({ view: 'words', tab: 'minutes' });
  };

  const keep = () => void act(() => patchMeeting(id, { keep_audio: !meeting.keep_audio }));
  const canKeep = (meeting.status === 'saved' || spoken) && meeting.has_audio;
  const actions: { icon: LucideIcon; label: string; onSelect: () => void; danger?: boolean }[] = [
    { icon: Pencil, label: t('meetings.menu.edit'), onSelect: () => setBox('edit') },
    { icon: FolderInput, label: t('meetings.menu.move'), onSelect: () => setBox('move') },
    ...(view === 'words' ? [{ icon: UsersRound, label: t('meetings.menu.voices'), onSelect: () => show({ view: 'voices' }) }] : []),
    ...(view === 'voices' ? [{ icon: FileText, label: t('meetings.voices.read'), onSelect: () => show({ view: 'words', tab: 'words' }) }] : []),
    ...(meeting.status === 'draft' ? [{ icon: ListRestart, label: t('meetings.review.again'), onSelect: () => void writeAgain() }] : []),
    ...(spoken && meeting.has_audio && meeting.status !== 'approved' && meeting.status !== 'reading'
      ? [{ icon: RotateCcw, label: t('meetings.menu.again'), onSelect: () => void hearAgain() }]
      : []),
    { icon: Trash2, label: t('meetings.menu.delete'), onSelect: () => void remove(), danger: true },
  ];
  const menu: SheetEntry[] = [
    ...actions.slice(0, -1),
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
    ...actions.slice(-1),
  ];

  const head: Head = {
    title: meeting.title,
    place: <PlaceTag projectId={meeting.project_id} projects={projects} />,
    badge: <StatusBadge meeting={meeting} />,
    note: (error || unsent) && (
      <>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {unsent && <UnsentCard unsent={unsent} onDrop={dropUnsent} />}
      </>
    ),
    menu,
    buttons: actions.map(({ icon: Icon, label, onSelect, danger }) => (
      <button key={label} type="button" className={`ibtn${danger ? ' danger' : ''}`} aria-label={label} title={label} onClick={onSelect}>
        <Icon aria-hidden="true" />
      </button>
    )),
  };
  const Box = box && (box === 'edit' ? EditBox : MoveBox);
  const opened = Box && (
    <Box
      meeting={meeting}
      projects={projects}
      onClose={() => setBox(null)}
      onSaved={(next) => {
        setMeeting(next);
        setBox(null);
      }}
    />
  );
  if (meeting.status === 'approved' && params.get('view') === 'send')
    return <SendView head={head} meeting={meeting} projects={projects} onPaper={closeSend} />;
  if (view && words)
    return (
      <>
        {view === 'voices' ? (
          <Voices
            head={{ ...head, back: isNamed(meeting) ? { label: t('meetings.words.back'), onClick: () => show() } : undefined }}
            meeting={meeting}
            words={words}
            projects={projects}
            onVoice={onVoice}
            onDone={(next) => {
              if (next) setMeeting(next);
              else void load();
              show();
            }}
          />
        ) : (
          <Transcript
            head={head}
            meeting={meeting}
            words={words}
            projects={projects}
            onLine={onLine}
            onKeep={keep}
            onVoices={() => show({ view: 'voices' })}
            onChanged={setMeeting}
            onAgain={() => void writeAgain()}
            onSend={openSend}
          />
        )}
        {opened}
      </>
    );

  let body: ReactNode;
  if (meeting.status === 'recording') {
    const fresh = where === 'unknown' && read !== null && read.at - Date.parse(meeting.updated_at) < FRESH_MS && meeting.duration_ms > 0;
    body = fresh || where === 'tab' ? (
      <div className="mt-card">
        <h2>{t('meetings.status.recording')}</h2>
        <p>{t(where === 'tab' ? 'meetings.rec.otherTab' : 'meetings.rec.elsewhere')}</p>
        <p className="mt-timer">{clock(meeting.duration_ms)}</p>
      </div>
    ) : (
      <Left meeting={meeting} limits={limits} sure={where === 'closed'} busy={live !== null} onError={setError} onFinished={setMeeting} />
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
        {!FOR_GOOD.includes(meeting.error ?? '') && (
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
  else if (meeting.status === 'listening') body = <Listening meeting={meeting} />;
  else if (spoken) body = !error && <p className="muted">{t('common.loading')}</p>;
  else body = <Saved meeting={meeting} onKeep={keep} onChanged={setMeeting} />;

  return (
    <Frame {...head}>
      <div className="mt-cols">
        <div className="mt-main">{body}</div>
        <Facts meeting={meeting} projects={projects} />
      </div>
      {opened}
    </Frame>
  );
}

/** Nobody sends sound any more: go on, or end with what is there. */
function Left({
  meeting,
  limits,
  sure,
  busy,
  onError,
  onFinished,
}: {
  meeting: Meeting;
  limits: Limits;
  /** The page that recorded was closed. Otherwise it may still run on another device, without a network or
   * paused, and hold sound that is nowhere else. */
  sure: boolean;
  /** Another meeting is recorded in this tab. */
  busy: boolean;
  onError: (text: string | null) => void;
  onFinished: (meeting: Meeting) => void;
}) {
  const { t } = useTranslation();
  const [working, setWorking] = useState(false);
  async function run(what: 'end' | 'resume', work: () => Promise<unknown>) {
    if (!sure) {
      const agreed = await confirm({
        title: t(`meetings.rec.here.${what}Title`),
        body: t(`meetings.rec.here.${what}`),
        confirmLabel: t(what === 'end' ? 'meetings.rec.endConfirm' : 'meetings.rec.resume'),
        tone: 'danger',
      });
      if (!agreed) return;
    }
    setWorking(true);
    onError(null);
    try {
      // A tab that was opened meanwhile.
      if ((await whereIs(meeting.id)) === 'tab') throw new Error(t('meetings.rec.otherTab'));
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
      <p>{t(sure ? 'meetings.rec.leftText' : 'meetings.rec.quietText', { time: clock(meeting.duration_ms) })}</p>
      {!sure && <p className="note-warn">{t('meetings.rec.quietWarn')}</p>}
      {busy && <p className="note-warn">{t('meetings.new.busy')}</p>}
      <div className="mt-two">
        <button type="button" className="secondary" disabled={off} onClick={() => void run('resume', async () => startLive(meeting, await openMic(), limits.max_minutes))}>
          <Mic aria-hidden="true" />
          {t('meetings.rec.resume')}
        </button>
        <button
          type="button"
          disabled={off}
          onClick={() =>
            void run('end', async () => {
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
        {(upload.offline || upload.full) && (
          <p className="note-warn" role="status">
            {t(upload.full ? 'meetings.up.full' : 'meetings.up.offline')}
          </p>
        )}
        <p className="muted small">{t('meetings.up.stay')}</p>
      </div>
    );
  const wrong = other || upload?.error === 'other';
  const refused = upload?.error === 'format' ? t('meetings.errors.format') : upload?.error === 'read' ? t('meetings.errors.read') : t('meetings.errors.upload');
  return (
    <div className="mt-card">
      <h2>{t('meetings.up.left')}</h2>
      {upload?.error && upload.error !== 'other' ? (
        <p className="error" role="alert">
          {refused}
        </p>
      ) : (
        <p>{t('meetings.up.leftText', { sent: size(receivedBytes(meeting)), size: size(meeting.file_bytes), name })}</p>
      )}
      {wrong && (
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

function Saved({ meeting, onKeep, onChanged }: { meeting: Meeting; onKeep: () => void; onChanged: (meeting: Meeting) => void }) {
  const player = useRef<PlayerHandle>(null);
  return (
    <>
      <div className="mt-card">
        {meeting.has_audio && <Player ref={player} src={audioUrl(meeting.id)} length={meeting.duration_ms} marks={meeting.marks} />}
        <KeepLine meeting={meeting} onKeep={onKeep} />
      </div>
      <NoWords meeting={meeting} onStarted={onChanged} />
      <Marked meeting={meeting} onPlay={meeting.has_audio ? (ms) => player.current?.playAt(ms) : undefined} />
    </>
  );
}
