// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for /api/meetings, /api/meeting-members and /api/meeting-terms (v0.1.30).
import { brainPath, request, requestBytes } from '../../api';

export type MeetingKind = 'project' | 'standup' | 'customer' | 'other';
export type MarkKind = 'important' | 'decision' | 'task';
export type MeetingStatus =
  | 'recording'
  | 'uploading'
  | 'processing'
  | 'failed'
  /** The sound alone; ``words_error`` says why there are no words. */
  | 'saved'
  | 'listening'
  /** The words are there, some voices still need a name. */
  | 'voices'
  /** Every voice has its name; ``review_error`` says why there is no draft. */
  | 'text'
  /** The Model reads the words. */
  | 'reading'
  /** Summary, decisions and tasks wait for the owner. */
  | 'draft'
  | 'approved';

export const KINDS: readonly MeetingKind[] = ['project', 'standup', 'customer', 'other'];
export const MARKS: readonly MarkKind[] = ['important', 'decision', 'task'];

export interface Mark {
  at_ms: number;
  kind: MarkKind;
}

export interface Attendee {
  /** null: no longer in the directory. */
  member_id: string | null;
  name: string;
  role: string;
}

export interface Meeting {
  id: string;
  title: string;
  kind: MeetingKind;
  /** null is "Họp chung". */
  project_id: string | null;
  source: 'record' | 'upload';
  status: MeetingStatus;
  error: string | null;
  consent_at: string;
  marks: Mark[];
  file_name: string | null;
  file_bytes: number;
  duration_ms: number;
  has_audio: boolean;
  audio_bytes: number;
  keep_audio: boolean;
  audio_delete_at: string | null;
  deleted_at: string | null;
  purge_at: string | null;
  started_at: string;
  ended_at: string | null;
  updated_at: string;
  words_error: string | null;
  /** Set while the listening waits for its turn. */
  wait_until: string | null;
  /** quota: no more today; busy: too many requests within a minute. */
  wait_reason: 'quota' | 'busy' | 'down' | 'model' | null;
  review_error: string | null;
  /** Tasks it put on the board. */
  given: number;
  /** Stretches heard, or requests to the Model answered. */
  progress: { done: number; total: number; checking: boolean } | null;
  attendees: Attendee[];
  /** Numbers of the pieces of an upload that arrived. */
  received: number[];
}

export interface Limits {
  max_minutes: number;
  max_upload_bytes: number;
  max_part_bytes: number;
  audio_days: number;
  /** A deleted meeting can be restored this long. */
  trash_days: number;
}

export interface MeetingList {
  meetings: Meeting[];
  limits: Limits;
}

export interface NewMeeting {
  title: string;
  kind: MeetingKind;
  project_id: string | null;
  member_ids: string[];
  consent: boolean;
  upload?: { name: string; size: number; head: string; held_at?: string };
}

export interface MeetingPatch {
  title?: string;
  kind?: MeetingKind;
  member_ids?: string[];
  keep_audio?: boolean;
  project_id?: string | null;
  /** It stays where it is: suggest no project. */
  place_ok?: true;
  /** When it was held. */
  started_at?: string;
}

/** Someone as one of the owner's Zalo accounts knows them. */
export interface ZaloFriend {
  account: string;
  id: string;
  name: string;
}

export interface ZaloAccount {
  id: string;
  name: string;
  /** Connected now. */
  ready: boolean;
}

export interface ZaloFound {
  accounts: ZaloAccount[];
  friends: ZaloFriend[];
}

export interface Member {
  id: string;
  name: string;
  role: string;
  email: string;
  project_ids: string[];
  zalo: ZaloFriend | null;
}

export type MemberInput = Omit<Member, 'id'>;

/** "": nobody said yet who it is. */
export type VoiceState = '' | 'member' | 'guest' | 'unknown';

export interface Voice {
  number: number;
  state: VoiceState;
  member_id: string | null;
  name: string;
  /** Whom Eve would guess, and from what. Never filled in by itself. */
  guess_member_id: string | null;
  guess_answered: number;
  guess_introduced: boolean;
  /** Another voice this one may be. */
  alike: number | null;
  turns: number;
  talk_ms: number;
  /** The line to recognise it by. */
  sample: number | null;
}

export interface Line {
  id: number;
  start_ms: number;
  end_ms: number;
  voice: number | null;
  text: string;
  edited: boolean;
}

export interface Words {
  voices: Voice[];
  lines: Line[];
  /** Stretches that could not be heard, [start, end] in ms. */
  missing: [number, number][];
}

export type NoteKind = 'summary' | 'decision' | 'open';

export interface Note {
  id: number;
  kind: NoteKind;
  text: string;
  /** Ids of the lines it stands on. */
  lines: number[];
  edited: boolean;
}

export interface Task {
  id: number;
  text: string;
  member_id: string | null;
  name: string;
  /** "YYYY-MM-DD", and the words of the meeting about it. */
  due: string | null;
  due_said: string;
  /** Dates the meeting named that contradict each other. */
  due_other: string[];
  lines: number[];
  chosen: boolean;
  minor: boolean;
  /** Eve thinks it is the same as this task. */
  same_as: number | null;
  by_hand: boolean;
  card_id: string | null;
  /** Taken out while this page is open. */
  dropped?: boolean;
}

export interface Review {
  notes: Note[];
  tasks: Task[];
  /** Stretches the Model could not read, [start, end] in ms. */
  missing: [number, number][];
  /** Stretches whose sound was never turned into words. */
  unheard: [number, number][];
  /** A voice got another name, or the meeting another day, since. */
  stale: boolean;
  place: { project_id: string; people: number; terms: number } | null;
  approved_at: string | null;
}

export interface TaskPatch {
  text?: string;
  member?: Pick<Member, 'id' | 'name'> | null;
  due?: string | null;
  chosen?: boolean;
  dropped?: boolean;
}

export type Template = 'business' | 'official';
export const TEMPLATES: readonly Template[] = ['business', 'official'];

export const INFO_FIELDS = ['org', 'unit', 'number', 'place', 'chair', 'secretary'] as const;
/** What the words do not tell and the owner fills in. */
export type MinutesInfo = Record<(typeof INFO_FIELDS)[number], string>;
export type MinutesPatch = Partial<MinutesInfo> & { template?: Template };

/** One piece of the paper; ``kind`` says which of the others are used (server: eve/meetings/paper.py). */
export interface PaperBlock {
  kind: 'pair' | 'title' | 'fact' | 'head' | 'items' | 'table' | 'text' | 'sign';
  text: string;
  label: string;
  left: string[];
  right: string[];
  items: string[];
  rows: string[][];
}

export interface Minutes {
  template: Template;
  info: MinutesInfo;
  /** How many tasks are different on the board since the approval. */
  board: number;
  /** The number Eve gives when none is filled in. */
  auto: string;
  /** Of the Word file. */
  file_name: string;
  blocks: PaperBlock[];
  /** The note in the Second Brain. ``changed`` by hand; ``stale``: the minutes are different now. */
  note: { path: string; changed: boolean; stale: boolean } | null;
  /** The font of the PDF lacks letters that are used here. */
  pdf_gaps: boolean;
}

export type Channel = 'zalo' | 'email';
export const CHANNELS: readonly Channel[] = ['zalo', 'email'];

export interface Recipient {
  member_id: string;
  name: string;
  role: string;
  /** Whether they can be reached this way. */
  zalo: boolean;
  email: boolean;
}

/** One message to one person. */
export interface Delivery {
  id: number;
  member_id: string | null;
  name: string;
  channel: Channel;
  /** ``unknown``: it was cut off and may have arrived. */
  state: 'waiting' | 'sending' | 'sent' | 'failed' | 'unknown';
  error: string | null;
  at: string;
}

export interface SendState {
  recipients: Recipient[];
  zalo: ZaloAccount[];
  zalo_error: boolean;
  /** The addresses it can be sent from. */
  mail: string[];
  sent: Delivery[];
}

export interface SendInput {
  /** The same for one press of the button, however often it is sent. */
  key: string;
  /** Each person with the ways to send to them. */
  to: { member_id: string; channels: Channel[] }[];
  subject: string;
  message: string;
  sender: string;
  /** The last message this page knows of: when there is a newer one nothing is sent. */
  last: number;
}

export interface Term {
  id: number;
  word: string;
  /** What it is often misheard as. */
  heard: string[];
  project_id: string | null;
}

/** The first bytes of a file as hex: the server says at once whether it is a recording. */
export async function fileHead(file: Blob): Promise<string> {
  const bytes = new Uint8Array(await file.slice(0, 16).arrayBuffer());
  return [...bytes].map((byte) => byte.toString(16).padStart(2, '0')).join('');
}

const at = (id: string, rest = '') => `/api/meetings/${encodeURIComponent(id)}${rest}`;

export const listMeetings = (deleted = false) =>
  request<MeetingList>('GET', `/api/meetings${deleted ? '?deleted=true' : ''}`, undefined, { background: true });
export const getMeeting = (id: string) => request<Meeting>('GET', at(id), undefined, { background: true });
export const createMeeting = (body: NewMeeting) => request<Meeting>('POST', '/api/meetings', body);
export const patchMeeting = (id: string, body: MeetingPatch) => request<Meeting>('PATCH', at(id), body);
export const trashMeeting = (id: string) => request<undefined>('DELETE', at(id));
export const restoreMeeting = (id: string) => request<Meeting>('POST', at(id, '/restore'));
/** Out of the trash for good, without waiting for its 30 days. */
export const purgeMeeting = (id: string) => request<undefined>('DELETE', at(id, '/trash'));
export const retryMeeting = (id: string) => request<Meeting>('POST', at(id, '/retry'));
export const startTake = (id: string) => request<{ take: number }>('POST', at(id, '/takes'));
export const putMarks = (id: string, marks: readonly Mark[]) => request<undefined>('PUT', at(id, '/marks'), { marks });
export const audioUrl = (id: string) => brainPath(at(id, '/audio'));

/** How long one piece may take before it is sent again. */
const PIECE_TIMEOUT_MS = 120_000;

/** One piece of sound. ``ms`` is the recorded time in it. */
export function putPart(id: string, take: number, seq: number, data: Blob, ms = 0, background = false): Promise<undefined> {
  const path = at(id, `/takes/${take}/parts/${seq}?ms=${Math.round(ms)}`);
  return requestBytes<undefined>('PUT', path, data, AbortSignal.timeout(PIECE_TIMEOUT_MS), undefined, background);
}

export const finishMeeting = (id: string, takes: { take: number; parts: number }[], acceptMissing = false) =>
  request<Meeting>('POST', at(id, '/finish'), { takes, accept_missing: acceptMissing });

/** Turn the sound into words. ``missing``: only the stretches that could not be heard. */
export const listenMeeting = (id: string, missing = false) => request<Meeting>('POST', at(id, '/listen'), { missing });
export const getWords = (id: string) => request<Words>('GET', at(id, '/words'), undefined, { background: true });
export const putVoice = (id: string, number: number, state: VoiceState, memberId: string | null = null) =>
  request<undefined>('PUT', at(id, `/voices/${number}`), { state, member_id: memberId });
export const confirmVoices = (id: string) => request<Meeting>('POST', at(id, '/voices/confirm'));
export const putLine = (id: string, line: number, text: string) => request<undefined>('PUT', at(id, `/lines/${line}`), { text });

/** Have the draft written, anew if there is one. */
export const readMeeting = (id: string) => request<Meeting>('POST', at(id, '/review'));
export const getReview = (id: string) => request<Review>('GET', at(id, '/review'), undefined, { background: true });
export const putNotes = (id: string, kind: NoteKind, texts: readonly string[], before: readonly string[]) =>
  request<Note[]>('PUT', at(id, `/review/notes/${kind}`), { texts, before });
export const addTask = (id: string, text: string) => request<Task>('POST', at(id, '/review/tasks'), { text });
export const patchTask = (id: string, task: number, { member, ...rest }: TaskPatch) =>
  request<Task>('PATCH', at(id, `/review/tasks/${task}`), { ...rest, ...(member !== undefined && { member_id: member?.id ?? null }) });
/** The name, with what the person does when somebody else in the list has the same one. */
export function nameAmong(who: { name: string; role: string }, all: readonly { name: string }[]): string {
  return who.role && all.filter((one) => one.name === who.name).length > 1 ? `${who.name} (${who.role})` : who.name;
}

/** ``seen``: refused when the draft is not the one on show any more. */
export const approveReview = (id: string, { notes, tasks }: Pick<Review, 'notes' | 'tasks'>) =>
  request<Meeting>('POST', at(id, '/review/approve'), {
    notes: Object.fromEntries((['summary', 'decision', 'open'] as const).map((kind) => [kind, notes.filter((n) => n.kind === kind).map((n) => n.text)])),
    tasks: tasks.filter((one) => !one.dropped).map(({ id: task, text, member_id, due, chosen }) => ({ id: task, text, member_id, due, chosen })),
  });

export const getMinutes = (id: string) => request<Minutes>('GET', at(id, '/minutes'), undefined, { background: true });
export const patchMinutes = (id: string, body: MinutesPatch) => request<Minutes>('PATCH', at(id, '/minutes'), body);
export const minutesUrl = (id: string, format: 'docx' | 'pdf') => brainPath(at(id, `/minutes/file?format=${format}`));
/** Write the note in the Second Brain; ``overwrite`` replaces one that was changed by hand. */
/** The tasks in the minutes as they are on the board now. */
export const followBoard = (id: string) => request<Minutes>('POST', at(id, '/minutes/board'));
export const saveNote = (id: string, overwrite = false) => request<Minutes>('POST', at(id, '/minutes/note'), { overwrite });

export const getSend = (id: string) => request<SendState>('GET', at(id, '/send'), undefined, { background: true });
export const sendMinutes = (id: string, body: SendInput) => request<SendState>('POST', at(id, '/send'), body);
export const sendAgain = (id: string, ids: readonly number[]) => request<SendState>('POST', at(id, '/send/retry'), { ids });
/** 32 letters; crypto.randomUUID is missing where Eve is opened without https. */
export const newKey = () => [...crypto.getRandomValues(new Uint8Array(16))].map((byte) => byte.toString(16).padStart(2, '0')).join('');

export const listTerms = () => request<Term[]>('GET', '/api/meeting-terms');
export const createTerm = (body: Omit<Term, 'id'>) => request<Term>('POST', '/api/meeting-terms', body);
export const deleteTerm = (id: number) => request<undefined>('DELETE', `/api/meeting-terms/${id}`);

export const findOnZalo = (account: string, query: string) =>
  request<ZaloFound>('POST', '/api/meeting-members/zalo', { account, query }, { background: true });

export const listMembers = () => request<Member[]>('GET', '/api/meeting-members');
export const createMember = (body: MemberInput) => request<Member>('POST', '/api/meeting-members', body);
export const patchMember = (id: string, body: Partial<MemberInput>) =>
  request<Member>('PATCH', `/api/meeting-members/${encodeURIComponent(id)}`, body);
export const deleteMember = (id: string) => request<undefined>('DELETE', `/api/meeting-members/${encodeURIComponent(id)}`);
