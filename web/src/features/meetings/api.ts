// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for /api/meetings and /api/meeting-members (v0.1.30).
import { brainPath, request, requestBytes } from '../../api';

export type MeetingKind = 'project' | 'standup' | 'customer' | 'other';
export type MarkKind = 'important' | 'decision' | 'task';
export type MeetingStatus = 'recording' | 'uploading' | 'processing' | 'saved' | 'failed';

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
  attendees: Attendee[];
  /** Numbers of the pieces of an upload that arrived. */
  received: number[];
}

export interface Limits {
  max_minutes: number;
  max_upload_bytes: number;
  max_part_bytes: number;
  audio_days: number;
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
  upload?: { name: string; size: number; head: string };
}

export interface MeetingPatch {
  title?: string;
  kind?: MeetingKind;
  member_ids?: string[];
  keep_audio?: boolean;
  project_id?: string | null;
}

export interface Member {
  id: string;
  name: string;
  role: string;
  email: string;
  project_ids: string[];
}

export type MemberInput = Omit<Member, 'id'>;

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

export const listMembers = () => request<Member[]>('GET', '/api/meeting-members');
export const createMember = (body: MemberInput) => request<Member>('POST', '/api/meeting-members', body);
export const patchMember = (id: string, body: Partial<MemberInput>) =>
  request<Member>('PATCH', `/api/meeting-members/${encodeURIComponent(id)}`, body);
export const deleteMember = (id: string) => request<undefined>('DELETE', `/api/meeting-members/${encodeURIComponent(id)}`);
