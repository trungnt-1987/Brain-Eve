// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The recording that runs right now (v0.1.30). It lives outside the screens: another page of Eve, a
// phone turned on its side or the lock screen does not stop it. Sound leaves the recorder every few
// seconds, goes to the browser's database first and then to the server, in order, again and again
// until the server has it. One recording at a time in one tab.
import { useSyncExternalStore } from 'react';

import { ApiError } from '../../api';
import { setRecording } from '../../recording';
import { finishMeeting, getMeeting, type Mark, type MarkKind, type Meeting, putMarks, putPart, startTake } from './api';
import { forget, forgetAll, heads, keep, leftIn, type Piece, tidy, waiting } from './pieces';

/** How often the recorder hands over what it heard. */
const SLICE_MS = 5000;
/** Enough for speech, about 20 MB an hour. */
const BITS_PER_SECOND = 48_000;
const TYPES = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/webm', 'audio/mp4'];
/** How often a recording that sends nothing asks whether its meeting is still there. */
const LOOK_MS = 10_000;
const WAIT_MS = [1000, 2000, 4000, 8000, 15_000];

/** starting: the microphone is asked for or open, and what waited goes out first. */
export type Phase = 'starting' | 'recording' | 'paused' | 'interrupted' | 'finishing';
/** mic: the microphone went away. full: the server's disk. gone: finished or deleted elsewhere. */
export type Problem = 'mic' | 'full' | 'gone';

/** Sound that only this browser has: the meeting was over before it could be sent. */
export interface Unsent {
  ms: number;
  /** One for each run of the recorder. */
  files: readonly File[];
}

export interface Live {
  meeting: string;
  phase: Phase;
  /** Recorded time, pauses left out. */
  ms: number;
  marks: readonly Mark[];
  /** Pieces the server does not have yet. */
  waiting: number;
  offline: boolean;
  problem: Problem | null;
  /** With ``gone``: what the meeting does not have. */
  unsent: Unsent | null;
  /** With ``gone``: nothing of it is only in memory any more, so another recording can begin. */
  over: boolean;
  /** The name of the microphone in use, as the browser gives it. */
  mic: string;
}

interface Session {
  meeting: string;
  /** Pieces made in each run of this page. */
  counts: Map<number, number>;
  queue: Piece[];
  /** The first piece of each of those runs. */
  heads: Piece[];
  marksDirty: boolean;
  maxMs: number;
  /** Recorded time before the current stretch. */
  before: number;
  /** When the current stretch began, null while nothing is recorded. */
  since: number | null;
  /** Recorded time already handed over in pieces. */
  handed: number;
  recorder: MediaRecorder | null;
  stream: MediaStream | null;
  /** Pieces on their way from the recorder to the queue. */
  storing: Promise<void>;
  pumping: boolean;
  /** When it was last asked whether the meeting is still there. */
  looked: number;
  timer: number | undefined;
}

let session: Session | null = null;
let live: Live | null = null;
const listeners = new Set<() => void>();
let wakeUp: (() => void) | null = null;

function tell(): void {
  setRecording(live && session?.stream ? { ms: live.ms, stop: leave } : null);
  listeners.forEach((listener) => listener());
}

function show(change: Partial<Live>): void {
  if (!live) return;
  live = { ...live, ...change };
  tell();
}

function clear(): void {
  session = null;
  live = null;
  wakeUp?.();
  window.removeEventListener('beforeunload', warn);
  tell();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The recording under way in this tab, or null. */
export const useLive = (): Live | null => useSyncExternalStore(subscribe, () => live);
export const currentLive = (): Live | null => live;

/** Closing the tab in the middle: the browser asks first. */
function warn(event: BeforeUnloadEvent): void {
  handOver();
  event.preventDefault();
}

/** Do not wait for the next slice: the page may be gone before it comes. */
function handOver(): void {
  if (session?.recorder?.state === 'recording') session.recorder.requestData();
}

// ---- which meeting this browser recorded last, to know it again after the page was closed
const MINE = 'eve.meeting.recording';
const lockName = (id: string) => `eve-meeting-${id}`;
let unlock: (() => void) | null = null;

function remember(id: string): void {
  localStorage.setItem(MINE, id);
  // Held for as long as this page lives, so another tab can tell a closed page from a running one.
  void navigator.locks?.request(lockName(id), () => new Promise<void>((resolve) => (unlock = resolve)));
}

function letGo(): void {
  unlock?.();
  unlock = null;
}

async function lockNames(): Promise<Set<string | undefined> | null> {
  if (!navigator.locks) return null;
  const { held = [] } = await navigator.locks.query();
  return new Set(held.map((one) => one.name));
}

/** Where a meeting is recorded that this page does not record: in another tab of this browser, by nobody
 * any more because the page of this browser that did was closed, or it cannot be known from here. */
export type Where = 'tab' | 'closed' | 'unknown';
export async function whereIs(id: string): Promise<Where> {
  const held = await lockNames();
  if (held?.has(lockName(id))) return 'tab';
  return held && localStorage.getItem(MINE) === id ? 'closed' : 'unknown';
}

/** Meetings of which this browser holds sound that was not sent and that no page of it records. */
export async function leftBehind(): Promise<string[]> {
  const held = await lockNames();
  return (await leftIn()).filter((id) => (live?.meeting !== id || live.over) && !held?.has(lockName(id)));
}

/** What is left in the browser of recordings that are over is removed. */
export async function tidyUp(): Promise<void> {
  const held = await lockNames();
  if (held) await tidy((id) => live?.meeting === id || held.has(lockName(id)));
}

// ------------------------------------------------------------------------------ what was not sent

const ENDINGS: readonly (readonly [string, string])[] = [
  ['mp4', 'm4a'],
  ['ogg', 'ogg'],
];

/** What this browser holds of a meeting and the server does not: ``more`` is what waits in memory alone. */
export async function unsentOf(meeting: string, more: readonly Piece[] = [], firsts: readonly Piece[] = []): Promise<Unsent | null> {
  const all = new Map<string, Piece>();
  for (const piece of [...(await waiting(meeting)), ...more]) all.set(`${piece.take}/${piece.seq}`, piece);
  if (all.size === 0) return null;
  const first = new Map([...(await heads(meeting)), ...firsts].map((piece) => [piece.take, piece]));
  const runs = new Map<number, Piece[]>();
  for (const piece of [...all.values()].sort((a, b) => a.take - b.take || a.seq - b.seq)) runs.set(piece.take, [...(runs.get(piece.take) ?? []), piece]);
  const files = [...runs].map(([take, pieces]) => {
    const head = first.get(take);
    const type = pieces[0]?.data.type || head?.data.type || 'audio/webm';
    const ending = ENDINGS.find(([part]) => type.includes(part))?.[1] ?? 'webm';
    const data = [...(head && pieces[0]?.seq !== 0 ? [head] : []), ...pieces].map((piece) => piece.data);
    return new File(data, `ghi-am-chua-gui-${take}.${ending}`, { type });
  });
  return { ms: [...all.values()].reduce((sum, piece) => sum + piece.ms, 0), files };
}

// ------------------------------------------------------------------------------ the microphone

export type MicProblem = 'unsupported' | 'denied' | 'missing';

export class MicError extends Error {
  constructor(readonly reason: MicProblem) {
    super(reason);
  }
}

/** Ask for the microphone. Done before the meeting is made: a refusal leaves nothing behind. */
export async function openMic(): Promise<MediaStream> {
  const devices = typeof navigator === 'undefined' ? undefined : navigator.mediaDevices;
  if (!devices?.getUserMedia || typeof MediaRecorder === 'undefined') throw new MicError('unsupported');
  try {
    // A room, not a call: the browser must not cut the quiet voices at the far end of the table.
    return await devices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: true },
    });
  } catch (error) {
    const name = error instanceof DOMException ? error.name : '';
    throw new MicError(name === 'NotFoundError' || name === 'NotReadableError' ? 'missing' : 'denied');
  }
}

export function closeMic(stream: MediaStream): void {
  stream.getTracks().forEach((track) => track.stop());
}

// ---- how loud it is, for the moving bars
let meter: { context: AudioContext; analyser: AnalyserNode; data: Uint8Array<ArrayBuffer> } | null = null;

function openMeter(stream: MediaStream): void {
  closeMeter();
  if (typeof AudioContext === 'undefined') return;
  try {
    const context = new AudioContext();
    const analyser = context.createAnalyser();
    analyser.fftSize = 512;
    context.createMediaStreamSource(stream).connect(analyser);
    meter = { context, analyser, data: new Uint8Array(analyser.fftSize) };
  } catch {
    meter = null; // no bars; the recording does not need them
  }
}

function closeMeter(): void {
  void meter?.context.close().catch(() => undefined);
  meter = null;
}

/** 0 (silent) to 1 (loud), right now. */
export function loudness(): number {
  if (!meter || live?.phase !== 'recording') return 0;
  meter.analyser.getByteTimeDomainData(meter.data);
  let sum = 0;
  for (const value of meter.data) sum += ((value - 128) / 128) ** 2;
  return Math.min(1, Math.sqrt(sum / meter.data.length) * 5);
}

// ---- a phone must not go to sleep: its browser would stop the microphone
let lock: WakeLockSentinel | null = null;

async function stayAwake(): Promise<void> {
  if (document.visibilityState !== 'visible' || !('wakeLock' in navigator)) return;
  try {
    lock = await navigator.wakeLock.request('screen');
    if (!session) await letSleep();
  } catch {
    // low battery or not allowed: the page says to keep the screen on
  }
}

async function letSleep(): Promise<void> {
  const held = lock;
  lock = null;
  await held?.release().catch(() => undefined);
}

function onVisible(): void {
  if (document.visibilityState === 'hidden') handOver();
  else if (live?.phase === 'recording') void stayAwake();
}

// ------------------------------------------------------------------------------------ recording

function recorded(s: Session): number {
  return s.before + (s.since === null ? 0 : performance.now() - s.since);
}

function hold(s: Session): void {
  s.before = recorded(s);
  s.since = null;
}

function tick(): void {
  if (!session) return;
  const ms = recorded(session);
  if (live && Math.floor(live.ms / 1000) !== Math.floor(ms / 1000)) show({ ms });
  if (ms >= session.maxMs && live?.phase === 'recording') void finishLive();
  // While sound is sent the server tells by itself that the meeting is over.
  const idle = live?.phase === 'paused' || live?.phase === 'interrupted';
  if (idle && live?.problem !== 'gone' && performance.now() - session.looked > LOOK_MS) void lookAgain();
}

/** Ask whether the meeting is still there to be recorded; stop when it was ended or deleted elsewhere. */
export async function lookAgain(): Promise<void> {
  const s = session;
  if (!s || live?.phase === 'finishing') return;
  s.looked = performance.now();
  const over = await getMeeting(s.meeting).then(
    (now) => now.status !== 'recording',
    (error: unknown) => isOver(error),
  );
  if (over && session === s && currentLive()?.phase !== 'finishing') await stopLost(s);
}

/** Begin a run of the recorder: on a new meeting, or going on after an interruption. */
async function run(s: Session, stream: MediaStream): Promise<void> {
  const { take } = await startTake(s.meeting);
  // Left, ended or over elsewhere meanwhile.
  if (session !== s || live?.phase !== 'starting') {
    closeMic(stream);
    return;
  }
  if (stream.getAudioTracks().some((track) => track.readyState === 'ended')) throw new MicError('missing');
  const type = TYPES.find((candidate) => MediaRecorder.isTypeSupported(candidate));
  const recorder = new MediaRecorder(stream, { ...(type && { mimeType: type }), audioBitsPerSecond: BITS_PER_SECOND });
  s.recorder = recorder;
  s.counts.set(take, 0);
  recorder.ondataavailable = (event) => {
    if (event.data.size === 0) return;
    const seq = s.counts.get(take) ?? 0;
    s.counts.set(take, seq + 1);
    const now = recorded(s);
    const piece: Piece = { meeting: s.meeting, take, seq, ms: Math.max(0, Math.round(now - s.handed)), data: event.data };
    s.handed = now;
    if (seq === 0) s.heads.push(piece);
    s.storing = s.storing.then(async () => {
      await keep(piece);
      s.queue.push(piece);
      show({ waiting: s.queue.length });
      void pump(s);
    });
  };
  // The microphone was pulled out, taken by a call, or its permission was withdrawn.
  const lost = () => {
    if (session !== s || s.recorder !== recorder || live?.phase === 'finishing') return;
    hold(s);
    release(s);
    show({ phase: 'interrupted', problem: 'mic', ms: s.before });
  };
  // Silent for a while (a phone call): said, and taken back when the sound returns.
  const silent = (on: boolean) => () => {
    if (s.recorder === recorder && live?.phase === 'recording') show({ problem: on ? 'mic' : null });
  };
  stream.getAudioTracks().forEach((track) => {
    track.addEventListener('ended', lost);
    track.addEventListener('mute', silent(true));
    track.addEventListener('unmute', silent(false));
  });
  recorder.onerror = lost;
  recorder.start(SLICE_MS);
  s.since = performance.now();
  s.handed = s.before;
  openMeter(stream);
  void stayAwake();
  show({ phase: 'recording', problem: null, mic: stream.getAudioTracks()[0]?.label ?? '' });
}

function release(s: Session): void {
  if (s.recorder && s.recorder.state !== 'inactive') s.recorder.stop();
  if (s.stream) closeMic(s.stream);
  s.recorder = null;
  s.stream = null;
  closeMeter();
  void letSleep();
  tell();
}

/** Take hold of a meeting in this tab: what an earlier page left is sent first. */
async function take(meeting: Meeting, maxMinutes: number, phase: Phase, stream: MediaStream | null): Promise<Session> {
  if (live?.over) drop();
  if (session) throw new Error('another recording is running');
  const s: Session = {
    meeting: meeting.id,
    counts: new Map(),
    queue: [],
    heads: [],
    marksDirty: false,
    maxMs: maxMinutes * 60_000,
    before: meeting.duration_ms,
    since: null,
    handed: meeting.duration_ms,
    recorder: null,
    stream,
    storing: Promise.resolve(),
    pumping: false,
    looked: performance.now(),
    timer: undefined,
  };
  session = s;
  live = { meeting: meeting.id, phase, ms: s.before, marks: meeting.marks, waiting: 0, offline: false, problem: null, unsent: null, over: false, mic: '' };
  tell();
  window.addEventListener('beforeunload', warn);
  remember(meeting.id);
  s.queue = await waiting(meeting.id);
  if (s.queue.length > 0) {
    show({ waiting: s.queue.length });
    await allSent(s);
    if (session !== s) return s;
    // Only the server knows which of them it had already.
    const { duration_ms } = await getMeeting(meeting.id);
    s.before = s.handed = duration_ms;
    show({ ms: duration_ms });
  }
  return s;
}

/** Record a meeting: a new one, or one whose page was closed in the middle. */
export async function startLive(meeting: Meeting, stream: MediaStream, maxMinutes: number): Promise<void> {
  // Pressed twice while the browser asked for the microphone: the first one goes on.
  if (live?.meeting === meeting.id && !live.over) {
    closeMic(stream);
    return;
  }
  let s: Session;
  try {
    s = await take(meeting, maxMinutes, 'starting', stream);
  } catch (error) {
    closeMic(stream);
    if (live?.meeting === meeting.id) leave();
    throw error;
  }
  // Left or ended while what waited went out.
  if (session !== s || live?.phase !== 'starting') {
    closeMic(stream);
    return;
  }
  s.timer = window.setInterval(tick, 250);
  try {
    await run(s, stream);
  } catch (error) {
    closeMic(stream);
    if (session === s) leave();
    throw error;
  }
}

/** Go on after the microphone was lost. */
export async function goOn(): Promise<void> {
  const s = session;
  if (!s || live?.phase !== 'interrupted') return;
  show({ phase: 'starting', problem: null });
  try {
    const stream = await openMic();
    if (session !== s || currentLive()?.phase !== 'starting') {
      closeMic(stream);
      return;
    }
    s.stream = stream;
    tell();
    await run(s, stream);
  } catch (error) {
    if (session === s && currentLive()?.phase === 'starting') {
      if (isOver(error)) {
        await stopLost(s);
        return;
      }
      release(s);
      show({ phase: 'interrupted' });
    }
    throw error;
  }
}

export function pauseLive(): void {
  if (!session?.recorder || live?.phase !== 'recording') return;
  session.recorder.pause();
  hold(session);
  void letSleep();
  show({ phase: 'paused', ms: session.before });
}

export function resumeLive(): void {
  if (!session?.recorder || live?.phase !== 'paused') return;
  session.recorder.resume();
  session.since = performance.now();
  void stayAwake();
  show({ phase: 'recording' });
}

export function addMark(kind: MarkKind): void {
  if (!session || !live) return;
  setMarks([...live.marks, { at_ms: Math.round(recorded(session)), kind }]);
}

export function removeMark(mark: Mark): void {
  if (live) setMarks(live.marks.filter((m) => m !== mark));
}

function setMarks(marks: readonly Mark[]): void {
  if (!session) return;
  session.marksDirty = true;
  show({ marks });
  void pump(session);
}

// -------------------------------------------------------------------------------------- sending

/** Wait, or less when the network comes back. */
function rest(ms: number): Promise<void> {
  return new Promise((resolve) => {
    const done = () => {
      window.clearTimeout(timer);
      window.removeEventListener('online', done);
      wakeUp = null;
      resolve();
    };
    const timer = window.setTimeout(done, ms);
    window.addEventListener('online', done);
    wakeUp = done;
  });
}

/** Eve itself says there is no such meeting; a 404 of a proxy or a tunnel on the way says nothing about it. */
export const isGone = (error: unknown): boolean => error instanceof ApiError && error.status === 404 && error.code === 'not_found';

/** Eve itself will never take this: trying again changes nothing. A page of a proxy has no code of Eve's. */
const isFinal = (error: unknown): error is ApiError =>
  isGone(error) || (error instanceof ApiError && error.code !== 'http_error' && [409, 410, 413, 422].includes(error.status));

/** The meeting was ended or deleted; a 409 about one number only means that another page sent it. */
const isOver = (error: unknown): boolean =>
  isGone(error) || (error instanceof ApiError && error.status === 409 && error.details.status !== undefined);

async function pump(s: Session): Promise<void> {
  if (s.pumping || live?.problem === 'gone') return;
  s.pumping = true;
  let tries = 0;
  while (session === s && (s.queue.length > 0 || s.marksDirty)) {
    const piece = s.queue[0];
    try {
      if (piece) {
        await putPart(piece.meeting, piece.take, piece.seq, piece.data, piece.ms, true);
        await forget(piece);
        s.queue = s.queue.filter((p) => p !== piece);
      } else {
        s.marksDirty = false;
        await putMarks(s.meeting, live?.marks ?? []);
      }
      tries = 0;
      show({ waiting: s.queue.length, offline: false, ...(live?.problem === 'full' && { problem: null }) });
    } catch (error) {
      if (isFinal(error)) {
        if (!piece) continue;
        if (isOver(error)) {
          await stopLost(s);
          break;
        }
        await forget(piece);
        s.queue = s.queue.filter((p) => p !== piece);
        continue;
      }
      if (!piece) s.marksDirty = true;
      const full = error instanceof ApiError && error.status === 507;
      show({ offline: !full, ...(full && { problem: 'full' as const }) });
      await rest(WAIT_MS[Math.min(tries, WAIT_MS.length - 1)] ?? 1000);
      tries += 1;
    }
  }
  s.pumping = false;
  drained?.();
}

let drained: (() => void) | null = null;

/** The meeting was finished or deleted on another device: stop. What the server did not take is offered
 * to the person, it is nowhere else. */
async function stopLost(s: Session): Promise<void> {
  if (live?.problem === 'gone') return;
  hold(s);
  show({ phase: 'interrupted', problem: 'gone', ms: s.before });
  await lastPiece(s);
  release(s);
  await s.storing;
  const unsent = await unsentOf(s.meeting, s.queue, s.heads);
  s.queue = [];
  s.marksDirty = false;
  wakeUp?.();
  if (!unsent) await forgetAll(s.meeting);
  // Where the browser has no database the page of the meeting is the only place that holds it.
  const over = !unsent || (await waiting(s.meeting)).length > 0;
  if (session !== s) return;
  letGo();
  show({ waiting: 0, offline: false, unsent, over });
}

async function allSent(s: Session): Promise<void> {
  await s.storing;
  while (session === s && (s.queue.length > 0 || s.marksDirty || s.pumping)) {
    void pump(s);
    await new Promise<void>((resolve) => (drained = resolve));
    drained = null;
  }
}

/** The recorder's last piece, handed over when it stops. */
function lastPiece(s: Session): Promise<void> {
  const recorder = s.recorder;
  if (!recorder || recorder.state === 'inactive') return Promise.resolve();
  return new Promise((resolve) => {
    recorder.addEventListener('stop', () => resolve(), { once: true });
    recorder.stop();
  });
}

/** End the meeting: the last sound, everything still waiting, then the server joins it.
 * Without a network it goes on trying; a page closed meanwhile can finish later. */
export async function finishLive(): Promise<Meeting | null> {
  const s = session;
  return !s || live?.phase === 'finishing' ? null : end(s);
}

async function end(s: Session): Promise<Meeting | null> {
  hold(s);
  show({ phase: 'finishing', ms: s.before, problem: null });
  await lastPiece(s);
  release(s);
  const done = await close(s);
  if (done && session === s) drop();
  return done;
}

async function close(s: Session): Promise<Meeting | null> {
  let acceptMissing = false;
  for (let tries = 0; session === s; ) {
    await allSent(s);
    if (session !== s || live?.problem === 'gone') return null;
    try {
      const counts = [...s.counts].map(([number, parts]) => ({ take: number, parts }));
      const meeting = await finishMeeting(s.meeting, counts, acceptMissing);
      await forgetAll(s.meeting);
      return meeting;
    } catch (error) {
      if (error instanceof ApiError && error.code === 'parts_missing' && !acceptMissing) {
        // Sent but not there: what this browser still has goes out again, the rest is lost.
        const missing = error.details.missing as [number, number][];
        const here = await waiting(s.meeting);
        s.queue = here.filter((p) => missing.some(([number, seq]) => number === p.take && seq === p.seq));
        acceptMissing = s.queue.length === 0;
        continue;
      }
      if (isFinal(error)) {
        await stopLost(s);
        return null;
      }
      show({ offline: true });
      await rest(WAIT_MS[Math.min(tries, WAIT_MS.length - 1)] ?? 1000);
      tries += 1;
    }
  }
  return null;
}

/** End a meeting whose page was closed before: nothing is recorded, what waits is sent. */
export async function finishLeft(meeting: Meeting): Promise<Meeting | null> {
  let s: Session;
  try {
    s = await take(meeting, Infinity, 'finishing', null);
  } catch (error) {
    if (live?.meeting === meeting.id) leave();
    throw error;
  }
  return session === s ? end(s) : null;
}

/** Stop here, like a page that was closed: the meeting can be ended or gone on with later, and what was
 * not sent waits in the browser. */
export function leave(): void {
  const s = session;
  if (!s) return;
  window.clearInterval(s.timer);
  release(s);
  letGo();
  clear();
  drained?.();
}

/** Forget the recording of this tab (the server keeps what it has). */
export function drop(): void {
  if (!session) return;
  leave();
  localStorage.removeItem(MINE);
}

document.addEventListener('visibilitychange', onVisible);
window.addEventListener('eve:sign-out', leave);
void tidyUp();
