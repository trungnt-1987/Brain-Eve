// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Trợ lý page's calls (v0.0.3 A1, A8): assistants, what they learned, workflows, runs, and
// the list state of each one (pin, mute, unread). Every change of a note answers with its git
// commit, so "Hoàn tác" can take it back through /api/brain/revert.
import { brainPath, request, requestBytes } from '../../api';

export interface PersonaListState {
  last_activity: string | null;
  unread: number;
  pinned: boolean;
  muted: boolean;
  muted_until: string | null;
  mute_forever: boolean;
}

export interface AgentSummary extends PersonaListState {
  slug: string;
  name: string;
  role: string;
  skills: string[];
  tags: string[];
  provider: string;
  model: string;
  /** ``mascot:<set>:<shape>:<palette>:<eyes>`` or "" (a mascot picked from the name shows). */
  avatar?: string;
  /** An uploaded picture; it wins over ``avatar``. */
  avatar_url?: string | null;
  /** Thinking level: off, low, medium, high, xhigh or ultra; "" follows the Model. */
  reasoning?: string;
  /** Tool use of a new chat with it: off, readonly, safe or full; "" = full (v0.1.16). */
  tool_mode?: string;
  files: number;
  links: number;
  /** Imported or written from a chat with third-party text: trusted once the owner saves it. */
  untrusted?: boolean;
}

export interface AssetFile {
  path: string;
  name: string;
  pinned: boolean;
  /** The note is still in the Brain. */
  exists: boolean;
}

export interface AssetLink {
  url: string;
  label: string;
  pinned: boolean;
}

export interface AssetRepo {
  repo: string;
  ref: string;
}

export interface AgentDetail extends AgentSummary {
  prompt: string;
  content_hash: string;
  file_list: AssetFile[];
  link_list: AssetLink[];
  repo_list?: AssetRepo[];
  memory: string;
  memory_path: string;
  /** Workflows that use this assistant: it cannot be deleted while they do. */
  workflows: string[];
  /** Installed from Eve Store and not changed since (QA4-007). */
  from_store?: boolean;
}

export interface CoreState extends Omit<PersonaListState, 'pinned'> {
  provider: string | null;
  model: string | null;
}

export interface AgentsList {
  agents: AgentSummary[];
  tags: { name: string; count: number }[];
  core: CoreState;
}

export interface AgentInput {
  name: string;
  role: string;
  prompt: string;
  skills: string[];
  provider: string;
  model: string;
  tags: string[];
  base_hash?: string | null;
  /** Left out: keep what is saved. "" clears. */
  avatar?: string;
  reasoning?: string;
  tool_mode?: string;
}

export interface Changed {
  slug?: string;
  commit: string | null;
}

export interface Lesson {
  id: number;
  text: string;
  scope: string;
  /** Where it applies: "dm" private chats, "team", "customers" (chatbots) or "all". */
  where: string;
  /** "self": the assistant learned it; "owner": written by hand. */
  source: string;
  created_at: string;
}

export interface WorkflowStep {
  agent: string;
  agent_name?: string;
  task: string;
  verify_agent: string;
  verify_name?: string;
  max_retries: number;
}

export interface WorkflowSummary {
  slug: string;
  name: string;
  description: string;
  group: string;
  active: boolean;
  steps: WorkflowStep[];
  content_hash: string;
  last_activity: string | null;
  unread: number;
  pinned: boolean;
  /** Assistants a step names that are gone. */
  missing_agents: string[];
  untrusted?: boolean;
}

export interface WorkflowInput {
  name: string;
  description: string;
  group: string;
  steps: WorkflowStep[];
  base_hash?: string | null;
}

export interface RunStep {
  i: number;
  agent: string;
  agent_name: string;
  task: string;
  output: string;
  verified: boolean | null;
  attempts: number;
  error: string;
  calls: { tool: string; status: string; arguments?: string }[];
  status: string;
}

export interface WorkflowRun {
  id: string;
  slug: string;
  name: string;
  number: number;
  source: string;
  status: string;
  input: string;
  output: string;
  error: string;
  steps: RunStep[];
  seconds: number;
  conversation_id: string | null;
  started_at: string;
  finished_at: string | null;
}

/** One item of a share package, with the text to read before adding it. */
export interface ImportItem {
  slug: string;
  name?: string;
  exists: boolean;
  /** Role, description of a workflow or of a skill. */
  role: string;
  /** Instructions, the steps' tasks, or the skill's text (cut at 1500 characters). */
  text: string;
  /** Notes an assistant names as its documents (they are added unpinned). */
  files?: string[];
}

export interface ImportPlan {
  kind: string;
  agents: ImportItem[];
  workflows: ImportItem[];
  skills: ImportItem[];
}

export type MuteChoice = '1h' | '4h' | 'morning' | 'forever';

const agentsBase = '/api/agents';
const agent = (slug: string) => `${agentsBase}/${encodeURIComponent(slug)}`;
const wfBase = '/api/workflows';
const workflow = (slug: string) => `${wfBase}/${encodeURIComponent(slug)}`;
const persona = (key: string) => `/api/personas/${encodeURIComponent(key)}`;

export const listAgents = () => request<AgentsList>('GET', agentsBase);
export const getAgent = (slug: string) => request<AgentDetail>('GET', agent(slug));
export const createAgent = (input: AgentInput) => request<Changed>('POST', agentsBase, input);
export const updateAgent = (slug: string, input: AgentInput) => request<Changed>('PUT', agent(slug), input);
export const deleteAgent = (slug: string) => request<Changed>('DELETE', agent(slug));
export const setAgentTags = (slug: string, tags: string[]) => request<Changed>('PUT', `${agent(slug)}/tags`, { tags });
export const renameTag = (old: string, next: string) =>
  request<Changed>('POST', `${agentsBase}/tags/rename`, { old, new: next });
export const deleteTag = (tag: string) => request<Changed>('POST', `${agentsBase}/tags/delete`, { tag });
export const addAgentFile = (slug: string, path: string, name = '') =>
  request<Changed>('POST', `${agent(slug)}/files`, { path, name });
export const addAgentLink = (slug: string, url: string, label = '') =>
  request<Changed>('POST', `${agent(slug)}/links`, { url, label });
export const addAgentRepo = (slug: string, repo: string, ref = '') =>
  request<Changed>('POST', `${agent(slug)}/repos`, { repo, ref });
export const uploadAgentAvatar = (slug: string, png: Blob) =>
  requestBytes<Changed & { avatar_url: string }>('PUT', `${agent(slug)}/avatar`, png, undefined, 'image/png');
export const uploadAgentFolder = (slug: string) => request<{ path: string }>('POST', `${agent(slug)}/upload-folder`, {});
export const removeAgentAvatar = (slug: string) => request<Changed>('DELETE', `${agent(slug)}/avatar`);

export interface AgentJob {
  id: string;
  /** team, goal or workflow. */
  source: 'team' | 'goal' | 'workflow';
  bucket: 'needs_you' | 'running' | 'waiting' | 'done';
  /** How a "done" job ended without its result. */
  outcome?: '' | 'cancelled' | 'stopped';
  title: string;
  detail: string;
  updated_at: string | null;
  /** Where the job lives, or "" when it is shown on this page. */
  href: string;
}
export const listAgentJobs = (slug: string) => request<{ jobs: AgentJob[] }>('GET', `${agent(slug)}/jobs`);
export const removeAsset = (slug: string, kind: 'file' | 'link' | 'repo', ref: string) =>
  request<Changed>('POST', `${agent(slug)}/assets/remove`, { kind, ref });
export const pinAsset = (slug: string, kind: 'file' | 'link', ref: string, pinned: boolean) =>
  request<Changed>('POST', `${agent(slug)}/assets/pin`, { kind, ref, pinned });
export const agentExportUrl = (slug: string) => brainPath(`${agent(slug)}/export`);

export const listLessons = (slug: string) => request<Lesson[]>('GET', `${agent(slug)}/lessons`);
export const addLesson = (slug: string, text: string) => request<Lesson>('POST', `${agent(slug)}/lessons`, { text });
export const editLesson = (slug: string, id: number, text: string) =>
  request<Lesson>('PUT', `${agent(slug)}/lessons/${id}`, { text });
export const revokeLesson = (slug: string, id: number) => request<Lesson>('DELETE', `${agent(slug)}/lessons/${id}`);
export const restoreLesson = (slug: string, id: number) =>
  request<Lesson>('POST', `${agent(slug)}/lessons/${id}/restore`);

export const pinPersona = (key: string, pinned: boolean) => request<null>('PUT', `${persona(key)}/pin`, { pinned });
export const mutePersona = (key: string, choice: MuteChoice | null) =>
  request<null>('PUT', `${persona(key)}/mute`, { choice });
export const openedPersona = (key: string) => request<null>('POST', `${persona(key)}/opened`);
export const setCoreModel = (provider: string | null, model: string | null) =>
  request<null>('PUT', '/api/personas/core/model', { provider, model });

export const listWorkflows = () => request<WorkflowSummary[]>('GET', wfBase);
export const getWorkflow = (slug: string) => request<WorkflowSummary>('GET', workflow(slug));
export const createWorkflow = (input: WorkflowInput) => request<Changed>('POST', wfBase, input);
export const updateWorkflow = (slug: string, input: WorkflowInput) => request<Changed>('PUT', workflow(slug), input);
export const deleteWorkflow = (slug: string) => request<Changed>('DELETE', workflow(slug));
export const setWorkflowActive = (slug: string, active: boolean) =>
  request<Changed>('POST', `${workflow(slug)}/active`, { active });
export const listRuns = (slug: string) => request<WorkflowRun[]>('GET', `${workflow(slug)}/runs`);
/** "Dừng" for a run that goes on in the background (its page was closed or reloaded). */
export const stopRun = (id: string) =>
  request<{ stopped: boolean }>('POST', `${wfBase}/runs/${encodeURIComponent(id)}/stop`);
export const getRun = (id: string) => request<WorkflowRun>('GET', `${wfBase}/runs/${encodeURIComponent(id)}`);
export const workflowExportUrl = (slug: string) => brainPath(`${workflow(slug)}/export`);

export const previewShare = (file: File) =>
  requestBytes<ImportPlan>('POST', `${agentsBase}/import/preview`, file, undefined, 'application/zip');
export const importShare = (file: File) =>
  requestBytes<ImportPlan & { commit: string | null }>('POST', `${agentsBase}/import`, file, undefined, 'application/zip');

/** Take back one change (a delete, an edit) by its commit. */
export const revertCommit = (sha: string) => request<{ commit: string }>('POST', '/api/brain/revert', { sha });
