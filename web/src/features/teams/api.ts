// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Team (v0.0.3 A4): group chats of assistants, their jobs, approvals and "Cài đặt Team".
import { request } from '../../api';

export type ApprovalMode = 'outside' | 'plan' | 'step' | 'auto';
export type CapName = 'task_turns' | 'task_steps' | 'help_depth' | 'mentions' | 'auto_jobs';

export interface Member {
  slug: string;
  name: string;
  role: string;
  leader: boolean;
  missing: boolean;
}

export interface Team {
  id: string;
  name: string;
  purpose: string;
  leader: string;
  status: 'active' | 'archived';
  approval: ApprovalMode;
  level: 1 | 2 | 3;
  caps: Record<CapName, number | null>;
  rev: number;
  members: Member[];
  jobs_open: number;
  approvals: number;
  last_message_id: number;
  created_at: string;
  updated_at: string;
}

export interface TeamList {
  teams: Team[];
  count: number;
  overload_at: number;
  cap_ranges: Record<CapName, [number, number]>;
}

export interface Decision {
  id: number;
  text: string;
  message_id: number | null;
  created_at: string;
}

export interface TeamDetail {
  team: Team;
  decisions: Decision[];
}

export interface TeamMessage {
  id: number;
  author: string;
  author_name: string;
  kind: 'chat' | 'job' | 'result' | 'system' | 'proposal' | 'approval';
  text: string;
  meta: {
    notes?: string[];
    status?: 'open' | 'accepted' | 'dismissed';
    title?: string;
    brief?: string;
    asks_owner?: boolean;
    untrusted?: boolean;
    attachments?: { name: string; path: string; kind: string; doc: number }[];
    step?: string;
    tools?: string[];
    [key: string]: unknown;
  };
  job_id: number | null;
  created_at: string;
}

export interface Pending {
  agent: string;
  name: string;
  role: string;
  status: 'queued' | 'running';
  job_id: number | null;
}

export interface Messages {
  messages: TeamMessage[];
  pending: Pending[];
}

export interface Step {
  id: number;
  kind: 'plan' | 'work' | 'help' | 'synthesize';
  agent: string;
  brief: string;
  status: string;
  output: string;
  seq: number;
  depth: number;
  job_rev: number;
  started_at: string | null;
  finished_at: string | null;
}

export interface Approval {
  id: number;
  job_id: number;
  step_id: number | null;
  kind: 'plan' | 'step' | 'action' | 'question';
  title: string;
  detail: string;
  held_ops: { tool: string; arguments: Record<string, unknown> }[];
  status: string;
  note: string;
  decided_by: string;
  decided_at: string | null;
  created_at: string;
}

export interface Job {
  id: number;
  team_id: string;
  title: string;
  brief: string;
  status: 'queued' | 'running' | 'blocked' | 'done' | 'cancelled' | 'failed';
  blocked: string;
  blocked_note: string;
  prio: number;
  rev: number;
  opened_by: string;
  result: string;
  caps: Partial<Record<CapName, number | null>>;
  turns: number;
  steps: number;
  created_at: string;
  updated_at: string;
  finished_at: string | null;
  step_list: Step[];
  approval_list: Approval[];
}

export interface TeamPatch {
  rev: number;
  name?: string;
  purpose?: string;
  leader?: string;
  approval?: ApprovalMode;
  level?: 1 | 2 | 3;
  caps?: Partial<Record<CapName, number | null>>;
  confirm?: boolean;
}

export type JobAction = 'top' | 'up' | 'down' | 'edit' | 'cancel' | 'retry' | 'extend';

const base = '/api/teams';
const one = (id: string) => `${base}/${encodeURIComponent(id)}`;

export const listTeams = (archived = false) =>
  request<TeamList>('GET', `${base}${archived ? '?archived=true' : ''}`, undefined, { background: true });
export const createTeam = (body: { name: string; purpose: string; members: string[]; leader: string }) =>
  request<Team>('POST', base, body);
export const getTeam = (id: string) => request<TeamDetail>('GET', one(id), undefined, { background: true });
export const updateTeam = (id: string, body: TeamPatch) => request<Team>('PATCH', one(id), body);
export const addMember = (id: string, agent: string) => request<Team>('POST', `${one(id)}/members`, { agent });
export const removeMember = (id: string, agent: string) =>
  request<Team>('DELETE', `${one(id)}/members/${encodeURIComponent(agent)}`);
export const archiveTeam = (id: string, on: boolean) => request<Team>('POST', `${one(id)}/archive`, { on });
export const deleteTeam = (id: string) => request<undefined>('DELETE', `${one(id)}?confirm=true`);
export const listMessages = (id: string, after = 0) =>
  request<Messages>('GET', `${one(id)}/messages${after ? `?after=${after}` : ''}`, undefined, { background: true });
export const postMessage = (id: string, text: string, clientMsgId: string, asJob: boolean, attachments: string[] = []) =>
  request<{ message: TeamMessage; job: Job | null; replies: string[]; created: boolean }>(
    'POST',
    `${one(id)}/messages`,
    { text, client_msg_id: clientMsgId, as_job: asJob, attachments },
  );
export const stopReplies = (id: string) => request<{ stopped: number }>('POST', `${one(id)}/stop`, {});
export const decideProposal = (id: string, messageId: number, accept: boolean) =>
  request<TeamMessage>('POST', `${one(id)}/proposals/${messageId}`, { accept });
export const listJobs = (id: string) => request<Job[]>('GET', `${one(id)}/jobs`, undefined, { background: true });
export const getJob = (id: string, jobId: number) =>
  request<Job>('GET', `${one(id)}/jobs/${jobId}`, undefined, { background: true });
export const jobCommand = (id: string, jobId: number, action: JobAction, brief?: string) =>
  request<Job>('POST', `${one(id)}/jobs/${jobId}/commands`, { action, brief });
export const listApprovals = (id: string) =>
  request<Approval[]>('GET', `${one(id)}/approvals`, undefined, { background: true });
export const decide = (id: string, approvalId: number, action: 'approve' | 'changes' | 'reject', key: string, note = '') =>
  request<Approval>('POST', `${one(id)}/approvals/${approvalId}`, { action, key, note });
export const pinDecision = (id: string, body: { text?: string; message_id?: number }) =>
  request<Decision>('POST', `${one(id)}/decisions`, body);
export const unpinDecision = (id: string, decisionId: number) =>
  request<undefined>('DELETE', `${one(id)}/decisions/${decisionId}`);

export interface TeamDoc {
  id: number;
  kind: 'file' | 'folder' | 'image' | 'link';
  name: string;
  path: string;
  url: string;
  chars: number;
  truncated: boolean;
  untrusted: boolean;
  added_by: string;
  added_at: string;
}

export interface TeamDocs {
  docs: TeamDoc[];
  folder: string | null;
  upload_folder: string;
  max_docs: number;
}

export const getDocs = (id: string) => request<TeamDocs>('GET', `${one(id)}/docs`, undefined, { background: true });
export const addDoc = (id: string, body: { path: string } | { url: string; name: string }) =>
  request<TeamDoc>('POST', `${one(id)}/docs`, body);
export const removeDoc = (id: string, docId: number) => request<undefined>('DELETE', `${one(id)}/docs/${docId}`);
export const makeUploadFolder = (id: string) => request<{ path: string }>('POST', `${one(id)}/docs/upload-folder`, {});
export interface TeamAsset {
  kind: 'file' | 'link';
  name: string;
  path: string;
  url: string;
  exists: boolean;
  message_id: number;
  at: string;
}
export const getAssets = (id: string) =>
  request<{ files: TeamAsset[]; links: TeamAsset[] }>('GET', `${one(id)}/assets`, undefined, { background: true });
export const setFolder = (id: string, path: string | null) => request<TeamDocs>('PUT', `${one(id)}/folder`, { path });

/** A key for one click: the same click sent twice decides once. */
export function clickKey(): string {
  const raw = typeof crypto !== 'undefined' && 'randomUUID' in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`;
  return raw.replace(/[^A-Za-z0-9_-]/g, '').slice(0, 40).padEnd(8, '0');
}
