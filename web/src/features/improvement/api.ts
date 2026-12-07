// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Cải tiến có kiểm chứng" (v0.0.3 Đợt 5, 5H, M0-M8): /api/improvement. Every change carries an
// event key, so pressing twice (or a retried request) never does the work twice.
import { request } from '../../api';

const base = '/api/improvement';
const enc = encodeURIComponent;

/** A fresh event key for one press of a button. */
export function eventKey(): string {
  const raw =
    typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
  return `ui-${raw}`.replace(/[^A-Za-z0-9._:-]/g, '').slice(0, 100);
}

export interface Policy {
  mode: 'off' | 'suggest';
  version: number;
  capabilities: Record<string, boolean>;
}

export interface Target {
  target_id: string;
  kind: 'skill' | 'agent';
  slug: string;
  source_hash: string;
  status: string;
  generation: number;
  revision_id: string | null;
  updated_at: string;
  /** "" while the file is what was captured; "changed" or "missing" otherwise. */
  drift?: string;
}

export interface Criterion {
  id?: string;
  kind: 'contains' | 'not_contains' | 'regex' | 'equals' | 'json_keys' | 'max_chars' | 'owner_confirm';
  value: string | number | string[];
  critical?: boolean;
  description?: string;
}

export interface Case {
  case_id: string;
  split: 'tuning' | 'qualification' | 'regression';
  family: string;
  title: string;
  seal: string;
  synthetic: boolean;
  active: boolean;
  input?: string;
  contract?: Criterion[];
}

export interface Candidate {
  candidate_id: string;
  ordinal: number;
  base_hash: string;
  content_hash: string;
  source: string;
  angle: string;
  hypothesis: string;
  authority: 'none' | 'active' | 'revoked';
  text?: string;
}

export interface ReportSummary {
  kind: 'tuning' | 'final';
  complete: boolean;
  outcomes: { win: number; tie: number; loss: number; unknown: number };
  p_value: number;
  regressions: string[];
  unstable: string[];
  mechanical_verdict: 'eligible' | 'rejected' | 'inconclusive';
  pilot: { numeric_gate: boolean; counts: Record<string, number>; repeats: number };
  model?: { provider: string; model: string };
}

export interface Report {
  report_id: string;
  candidate_id: string;
  kind: 'tuning' | 'final';
  summary: ReportSummary;
  created_at: string;
}

export interface Experiment {
  experiment_id: string;
  target_id: string;
  base_hash: string;
  title: string;
  failure: string;
  region: { start: number; end: number } | null;
  status: 'open' | 'running' | 'closed';
  choice: string;
  provider: string;
  model: string;
  generation: number;
  created_at: string;
  candidates?: Candidate[];
  reports?: Report[];
  running?: boolean;
  base_text?: string;
}

export interface Trial {
  trial_id: string;
  phase: string;
  arm: string;
  case_id: string;
  case_title: string;
  repeat: number;
  status: string;
  verdict: string;
  provider: string;
  model: string;
  output_hash: string;
  criteria: { id: string; kind: string; critical: boolean; verdict: string }[];
  error: string;
  output?: string;
}

export interface Pointer {
  pointer_id: string;
  kind: 'skill' | 'routing' | 'procedure' | 'bundle';
  target_id: string;
  ref_id: string;
  agent_slug: string;
  scope: Record<string, unknown>;
  evidence_level: string;
  bundle_id: string;
  state: string;
  reason: string;
  generation: number;
  allocation_pct: number | null;
  canary_state: string;
  created_at: string;
}

export interface Exposure {
  exposure_id: number;
  conversation_id: string;
  arm: 'new' | 'base';
  verdict: string;
  created_at: string;
}

export interface Canary {
  pointer: Pointer;
  exposures: Exposure[];
  summary: Record<string, unknown>;
}

export interface Grant {
  grant_id: string;
  target_id: string;
  agent_slug: string;
  allocation_pct: number;
  status: string;
  generation: number;
}

export interface RoutingCandidate {
  routing_id: string;
  description: string;
  verdict: string;
  report: { outcomes: { win: number; loss: number; tie: number }; p_value: number; required_loss_count: number };
  created_at: string;
}

export interface Procedure {
  procedure_id: string;
  agent_slug: string;
  text: string;
  source: string;
  status: string;
  created_at: string;
}

export interface TeamPin {
  pin_id: string;
  task_id: string;
  manifest_hash: string;
  created_at: string;
}

export interface TeamTrial {
  trial_id: string;
  baseline_pin_id: string;
  candidate_pin_id: string;
  change: Record<string, string>;
  report: Record<string, unknown>;
  created_at: string;
}

export interface Need {
  family: string;
  score: number;
  sources: string[];
}

export interface Governance {
  live: Pointer[];
  count: number;
  grants: number;
  policy: Policy;
}

// M0
export const getPolicy = () => request<Policy>('GET', `${base}/policy`);
export const setPolicy = (mode: Policy['mode'], expected_version: number) =>
  request<Policy>('PUT', `${base}/policy`, { mode, expected_version, event_key: eventKey() });
export const listTargets = (kind?: 'skill' | 'agent') =>
  request<Target[]>('GET', `${base}/targets${kind ? `?kind=${kind}` : ''}`);
export const capture = (kind: 'skill' | 'agent', slug: string, expected_generation?: number) =>
  request<{ target_id: string; generation: number }>('POST', `${base}/targets/capture`, {
    kind,
    slug,
    event_key: eventKey(),
    ...(expected_generation ? { expected_generation } : {}),
  });

// M1
export const listCases = (target: string) => request<Case[]>('GET', `${base}/targets/${enc(target)}/cases`);
export const addCase = (
  target: string,
  body: { input: string; contract: Criterion[]; split: string; family: string; title: string },
) => request<{ case_id: string; split: string }>('POST', `${base}/targets/${enc(target)}/cases`, { ...body, event_key: eventKey() });
export const retireCase = (id: string) => request('POST', `${base}/cases/${enc(id)}/retire`, { event_key: eventKey() });

// M2
export const listExperiments = (target: string) =>
  request<Experiment[]>('GET', `${base}/experiments?target_id=${enc(target)}`);
export const getExperiment = (id: string) => request<Experiment>('GET', `${base}/experiments/${enc(id)}`);
export const getTrials = (id: string) => request<Trial[]>('GET', `${base}/experiments/${enc(id)}/trials`);
export const createExperiment = (target_id: string, title: string, failure: string) =>
  request<{ experiment_id: string }>('POST', `${base}/experiments`, { target_id, title, failure, event_key: eventKey() });
export const setRegion = (id: string, start: number, end: number, expected_generation: number) =>
  request('POST', `${base}/experiments/${enc(id)}/region`, { start, end, expected_generation, event_key: eventKey() });
export const stageCandidate = (id: string, text: string, hypothesis: string) =>
  request('POST', `${base}/experiments/${enc(id)}/candidates`, { text, hypothesis, event_key: eventKey() });
export const eveWrites = (id: string) => request<{ items: unknown[] }>('POST', `${base}/experiments/${enc(id)}/write`);
export const runComparison = (id: string, phase: 'tuning' | 'final') =>
  request<{ trials: number }>('POST', `${base}/experiments/${enc(id)}/run`, { phase });
export const stopComparison = () => request('POST', `${base}/experiments/stop`);
export const chooseExperiment = (id: string, choice: string, expected_generation: number) =>
  request('POST', `${base}/experiments/${enc(id)}/choose`, { choice, expected_generation, event_key: eventKey() });
export const authorize = (c: Candidate, grant: boolean) =>
  request('POST', `${base}/candidates/${enc(c.candidate_id)}/authority`, {
    grant,
    before_hash: c.base_hash,
    after_hash: c.content_hash,
    event_key: eventKey(),
  });
export const confirmCriterion = (trial: Trial, criterion_id: string, verdict: 'pass' | 'fail') =>
  request('POST', `${base}/trials/${enc(trial.trial_id)}/confirm`, { criterion_id, verdict, output_hash: trial.output_hash });

// M2E / M3
export const listSkillPointers = (target?: string) =>
  request<Pointer[]>('GET', `${base}/skill-pointers${target ? `?target_id=${enc(target)}` : ''}`);
export const applySkill = (candidate_id: string, agent: string, allocation_pct: number | null) =>
  request<Pointer>('POST', `${base}/skill-pointers`, {
    candidate_id,
    agent,
    ...(allocation_pct ? { allocation_pct } : {}),
    event_key: eventKey(),
  });
export const revertSkill = (p: Pointer) =>
  request('POST', `${base}/skill-pointers/${enc(p.pointer_id)}/revert`, { expected_generation: p.generation, event_key: eventKey() });
export const getCanary = (p: Pointer) => request<Canary>('GET', `${base}/skill-pointers/${enc(p.pointer_id)}/canary`);
export const setVerdict = (exposure: number, verdict: 'pass' | 'fail') =>
  request('POST', `${base}/exposures/${exposure}/verdict`, { verdict });
export const promote = (p: Pointer) =>
  request('POST', `${base}/skill-pointers/${enc(p.pointer_id)}/promote`, { expected_generation: p.generation, event_key: eventKey() });
export const listGrants = (target?: string) =>
  request<Grant[]>('GET', `${base}/grants${target ? `?target_id=${enc(target)}` : ''}`);
export const addGrant = (target_id: string, agent: string, allocation_pct: number) =>
  request('POST', `${base}/grants`, { target_id, agent, allocation_pct, event_key: eventKey() });
export const revokeGrant = (g: Grant) =>
  request('POST', `${base}/grants/${enc(g.grant_id)}/revoke`, { expected_generation: g.generation, event_key: eventKey() });

// M4
export const getRouting = (target: string) =>
  request<{ candidates: RoutingCandidate[]; overlays: Pointer[] }>('GET', `${base}/routing?target_id=${enc(target)}`);
export const evaluateRouting = (target_id: string, description: string, cases: unknown[]) =>
  request<{ routing_id: string; verdict: string }>('POST', `${base}/routing/evaluate`, {
    target_id,
    description,
    cases,
    event_key: eventKey(),
  });
export const applyRouting = (id: string) => request('POST', `${base}/routing/${enc(id)}/apply`, { event_key: eventKey() });
export const revertRouting = (p: Pointer) =>
  request('POST', `${base}/routing-pointers/${enc(p.pointer_id)}/revert`, { expected_generation: p.generation, event_key: eventKey() });

// M5 / M6
export const listProcedures = (agent?: string) =>
  request<{ procedures: Procedure[]; overlays: Pointer[]; bundles: Pointer[] }>(
    'GET',
    `${base}/procedures${agent ? `?agent=${enc(agent)}` : ''}`,
  );
export const stageProcedure = (agent: string, text: string) =>
  request<{ procedure_id: string }>('POST', `${base}/procedures`, { agent, text, event_key: eventKey() });
export const applyProcedure = (id: string, surfaces: string[]) =>
  request('POST', `${base}/procedures/${enc(id)}/apply`, { surfaces, owner_confirmed: true, event_key: eventKey() });
export const revertProcedure = (p: Pointer) =>
  request('POST', `${base}/procedure-pointers/${enc(p.pointer_id)}/revert`, { expected_generation: p.generation, event_key: eventKey() });
export const applyBundle = (agent: string, candidate_id: string, procedure_id: string) =>
  request('POST', `${base}/bundles`, { agent, candidate_id, procedure_id, owner_confirmed: true, event_key: eventKey() });
export const revertBundle = (p: Pointer) =>
  request('POST', `${base}/bundles/${enc(p.pointer_id)}/revert`, { expected_generation: p.generation, event_key: eventKey() });

// M7
export const getTeamTrials = (team: string) =>
  request<{ pins: TeamPin[]; trials: TeamTrial[]; transfers: unknown[] }>('GET', `${base}/teams/${enc(team)}`);
export const pinTeam = (team_id: string, task_id: string) =>
  request('POST', `${base}/team-pins`, { team_id, task_id, event_key: eventKey() });
export const recordTeamTrial = (
  baseline_pin_id: string,
  candidate_pin_id: string,
  change: Record<string, string>,
  result: string,
  note: string,
) =>
  request('POST', `${base}/team-trials`, { baseline_pin_id, candidate_pin_id, change, result, note, event_key: eventKey() });
export const transfer = (procedure_id: string, target_kind: string, target_ref: string) =>
  request('POST', `${base}/transfers`, { procedure_id, target_kind, target_ref, event_key: eventKey() });

// M8
export const getNeeds = () => request<Need[]>('GET', `${base}/needs`);
export const getGovernance = () => request<Governance>('GET', `${base}/governance`);
export const suspendAll = () =>
  request<{ suspended: number; grants_revoked: number }>('POST', `${base}/governance/suspend-all`, { event_key: eventKey() });
export const exportPackage = (procedure_ids: string[]) =>
  request<{ package: Record<string, unknown> }>('POST', `${base}/export`, { procedure_ids, event_key: eventKey() });
export const importPackage = (pkg: Record<string, unknown>) =>
  request<{ items: { agent_slug: string; result: string; reason?: string }[] }>('POST', `${base}/imports`, {
    package: pkg,
    event_key: eventKey(),
  });
export const listImports = () => request<Procedure[]>('GET', `${base}/imports`);
