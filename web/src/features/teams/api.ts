// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Team (v0.0.3 A4): group chats of assistants, their jobs, approvals and "Cài đặt Team".
import { brainPath, request, requestBytes } from '../../api';

export type ApprovalMode = 'outside' | 'plan' | 'step' | 'auto';
export type CapName =
  | 'task_turns'
  | 'task_steps'
  | 'help_depth'
  | 'mentions'
  | 'auto_jobs'
  | 'judge_daily'
  | 'volunteer_k'
  | 'react_k'
  | 'judge_off_batch';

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
  kind: 'chat' | 'job' | 'result' | 'system' | 'proposal' | 'approval' | 'opportunity';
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
    /** 4D: the judge decision this assistant spoke up on (nobody called it). */
    volunteer?: number;
    judge_kind?: string;
    judge_hint?: { decision: number; agent: string; name: string; code: string };
    opportunity?: OpportunityCard;
    /** 4E: the "waits for acceptance" card of a job. */
    acceptance?: {
      job: number;
      revision: number;
      round: number;
      contract_version?: number;
      manifest_hash?: string;
      decided: string;
    };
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

// ---------------------------------------------------------------------- 4D: judge and emoji
export type Eagerness = 'low' | 'medium' | 'high';
export type JudgeLabel = 'should_speak' | 'should_silent' | '';

export interface JudgeMember {
  agent: string;
  name: string;
  eagerness: Eagerness;
  offset: number;
  threshold: number;
  resonance: boolean;
}

export interface JudgeDecision {
  id: number;
  agent: string;
  name: string;
  message_id: number;
  root_id: number;
  kind: 'direct' | 'message' | 'related' | 'wait' | 'clarify';
  verdict: 'speak' | 'wait' | 'silent';
  score: number | null;
  threshold: number | null;
  reason: string;
  code: string;
  volunteer: boolean;
  reply_id: number | null;
  ask_clarify: string;
  react: string;
  react_note: string;
  features: Record<string, unknown>;
  excerpt: string;
  label: JudgeLabel;
  label_effect: string;
  created_at: string;
}

export interface JudgePage {
  members: JudgeMember[];
  decisions: JudgeDecision[];
}

export interface Reaction {
  id: number;
  message_id: number;
  reactor: string;
  name: string;
  value: string;
  emoji: string;
  source: string;
}

export const getJudge = (id: string, agent = '') =>
  request<JudgePage>('GET', `${one(id)}/judge${agent ? `?agent=${encodeURIComponent(agent)}` : ''}`, undefined, {
    background: true,
  });
export const setEagerness = (id: string, agent: string, eagerness: Eagerness) =>
  request<{ agent: string; eagerness: Eagerness }>('PUT', `${one(id)}/judge/members/${encodeURIComponent(agent)}`, {
    eagerness,
  });
export const labelDecision = (id: string, decisionId: number, label: JudgeLabel) =>
  request<JudgeDecision>('POST', `${one(id)}/judge/decisions/${decisionId}/label`, { label });
export const reactToMessage = (id: string, messageId: number, emoji: string | null) =>
  request<Reaction[]>('PUT', `${one(id)}/messages/${messageId}/reaction`, { emoji });
export const listReactions = (id: string, after = 0) =>
  request<Reaction[]>('GET', `${one(id)}/reactions?after=${after}`, undefined, { background: true });

// ---------------------------------------------------------------------- 4D: department goal
export type OpportunityKind = 'file_changed' | 'job_failed' | 'test_failing' | 'connection_down';

export interface OpportunityCard {
  id: string;
  kind: OpportunityKind;
  source: string;
  ref: string;
  reason: string;
  benefit: string;
  evidence: string[];
  status: string;
  job_id: number | null;
}

export interface Mandate {
  team_id: string;
  version: number;
  status: 'off' | 'active' | 'paused' | 'revoked';
  outcome: string;
  metrics: string[];
  sources: string[];
  scope: string;
  budget: { observe_per_day: number; jobs_per_day: number };
  cadence_min: number;
  autonomy: { act: OpportunityKind[]; approve: OpportunityKind[]; propose: OpportunityKind[] };
  stop: { max_open_jobs?: number };
  updated_by: string;
  updated_at: string;
  observed_at: string | null;
}

export interface Opportunity extends OpportunityCard {
  version: number;
  decision: string;
  message_id: number | null;
  decided_by: string;
  created_at: string;
  expires_at: string;
}

export interface Observation {
  id: number;
  source: string;
  ref: string;
  ok: boolean;
  summary: Record<string, unknown>;
  observed_at: string;
}

export interface MandatePage {
  mandate: Mandate | null;
  opportunities: Opportunity[];
  observations: Observation[];
  versions: { version: number; by: string; at: string }[];
}

export interface MandateIn {
  outcome: string;
  metrics: string[];
  sources: string[];
  scope: string;
  budget: { observe_per_day: number; jobs_per_day: number };
  cadence_min: number;
  autonomy: { act: OpportunityKind[]; approve: OpportunityKind[]; propose: OpportunityKind[] };
  stop: { max_open_jobs: number | null };
}

export const getMandate = (id: string) =>
  request<MandatePage>('GET', `${one(id)}/mandate`, undefined, { background: true });
export const putMandate = (id: string, body: MandateIn) => request<MandatePage>('PUT', `${one(id)}/mandate`, body);
export const setMandateStatus = (id: string, status: 'active' | 'paused' | 'off') =>
  request<MandatePage>('POST', `${one(id)}/mandate/status`, { status });
export const revokeMandate = (id: string) => request<MandatePage>('POST', `${one(id)}/mandate/revoke`, {});
export const decideOpportunity = (id: string, oppId: string, accept: boolean) =>
  request<Opportunity>('POST', `${one(id)}/opportunities/${oppId}`, { accept });

// -- acceptance of a job (4E) ---------------------------------------------------------------------
export type CriterionKind = 'file_exists' | 'file_contains' | 'json_keys' | 'command_ok' | 'owner_confirm';

export interface Criterion {
  kind: CriterionKind;
  label: string;
  path?: string;
  min_chars?: number;
  must_contain?: string[];
  keys?: string[];
  command?: string;
  target?: 'file' | 'message';
  requires_isolated_checker?: boolean;
}

/** A product the template says the job must hand in, or a source pinned by its hash. */
export interface ContractOutput {
  target: 'file' | 'message';
  path?: string;
  label?: string;
  sha256?: string;
}

export interface AcceptanceCheck {
  idx: number;
  kind: CriterionKind | 'expected_message' | 'source_snapshot';
  verdict: 'pass' | 'fail' | 'unknown';
  evidence: {
    path?: string;
    detail?: string;
    exit?: number;
    output?: string;
    sha256?: string;
    size?: number;
    command?: string;
    script?: string;
    [key: string]: unknown;
  };
}

export interface Acceptance {
  job_id: number;
  criteria: Criterion[];
  fix_rounds: number;
  rounds_used: number;
  status: 'pending' | 'checking' | 'fixing' | 'review' | 'passed' | 'accepted' | 'failed';
  revision: number;
  job_rev: number;
  round: number;
  confirmed_by: string;
  confirmed_at: string | null;
  set_by: string;
  set_at: string;
  last: AcceptanceCheck[];
  history: { round: number; revision: number; at: string; verdict: 'pass' | 'fail' | 'review' }[];
  stale: string[];
  waiting: boolean;
  editable: boolean;
  origin: 'owner' | 'template' | 'fallback';
  template_version: number | null;
  contract_version: number;
  contract_hash: string;
  expected_outputs: ContractOutput[];
  source_refs: ContractOutput[];
  manifest_hash: string;
  completion_valid: boolean;
  verification: 'verified' | 'legacy_unverified' | 'pending';
}

export const getAcceptance = (id: string, jobId: number) =>
  request<{ acceptance: Acceptance | null }>('GET', `${one(id)}/jobs/${jobId}/acceptance`);
export const putAcceptance = (id: string, jobId: number, criteria: Criterion[], fixRounds: number) =>
  request<{ acceptance: Acceptance | null }>('PUT', `${one(id)}/jobs/${jobId}/acceptance`, {
    criteria,
    fix_rounds: fixRounds,
  });
export const decideAcceptance = (
  id: string,
  jobId: number,
  body: {
    decision: 'accept' | 'reject';
    note?: string;
    revision?: number;
    round?: number;
    contract_version?: number;
    manifest_hash?: string;
    decision_key: string;
  },
) => request<{ acceptance: Acceptance | null }>('POST', `${one(id)}/jobs/${jobId}/acceptance/decide`, body);

// -- quality policy, template and usage (4E, owner table 7 E4) -----------------------------------
export interface QualityPolicy {
  enabled: boolean;
  cost_behavior: 'observe_only';
  limit_migration: 'retain' | 'observe';
  reference_usd: number | null;
  limit_migration_selected: boolean;
  limit_migrated_at: string | null;
  explicit_caps: string[];
}

export interface QualityTemplate {
  version: number;
  criteria: Criterion[];
  fix_rounds: number;
  expected_outputs: ContractOutput[];
  source_refs: ContractOutput[];
  created_at: string;
  actor: string;
}

export interface UsageCounts {
  attempts: number;
  requests: number;
  tokens_in: number;
  tokens_out: number;
}

export interface Usage extends UsageCounts {
  roles: Record<string, UsageCounts>;
  money: { reported_usd: number | null; estimated_usd: number | null; subscription_equivalent_usd: number | null };
  coverage: { status: 'observed' | 'partial' };
  reference_usd: number | null;
}

export interface Quality {
  policy: QualityPolicy;
  template: QualityTemplate | null;
  usage: Usage;
}

export const getQuality = (id: string) => request<Quality>('GET', `${one(id)}/quality`);
export const putQualityPolicy = (
  id: string,
  body: { enabled?: boolean; limit_migration?: 'retain' | 'observe'; reference_usd?: number | null },
) => request<Quality>('PUT', `${one(id)}/quality-policy`, body);
export const putAcceptanceTemplate = (
  id: string,
  body: {
    expected_version: number;
    criteria: Criterion[];
    fix_rounds: number;
    expected_outputs: ContractOutput[];
    source_refs: ContractOutput[];
  },
) => request<Quality>('PUT', `${one(id)}/acceptance-template`, body);
export const getJobUsage = (id: string, jobId: number) => request<Usage>('GET', `${one(id)}/jobs/${jobId}/usage`);

// Share a team as one file and take one in (v0.4.0, F9).
export interface TeamShareAgent {
  slug: string;
  name: string;
  role: string;
  /** The assistant's instructions, cut at 1500 characters: read before importing. */
  text: string;
  /** An assistant with this name already exists here; the file's version is not used. */
  exists: boolean;
  /** Not in the file and not here: left out of the team. */
  missing: boolean;
}

export interface TeamSharePlan {
  kind: 'team';
  team: { name: string; purpose: string; leader: string; decisions: string[] };
  agents: TeamShareAgent[];
  skills: { slug: string; exists: boolean; role: string; text: string }[];
  missing: string[];
}

export const teamExportUrl = (id: string, decisions: boolean) =>
  brainPath(`${one(id)}/export${decisions ? '' : '?decisions=false'}`);
export const previewTeamShare = (file: File) =>
  requestBytes<TeamSharePlan>('POST', `${base}/import/preview`, file, undefined, 'application/zip');
export const importTeamShare = (file: File, decisions: boolean) =>
  requestBytes<{ team: Team; added: string[]; missing: string[]; decisions: number }>(
    'POST',
    `${base}/import${decisions ? '?decisions=true' : ''}`,
    file,
    undefined,
    'application/zip',
  );
