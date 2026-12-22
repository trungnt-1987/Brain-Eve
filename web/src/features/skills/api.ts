// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Kỹ năng page's calls (v0.0.3 A8): /api/skills. Every change answers with its git commit,
// so "Hoàn tác" can take it back through /api/brain/revert.
import { brainPath, request, requestBytes } from '../../api';

export interface SkillSummary {
  slug: string;
  name: string;
  description: string;
  group: string;
  enabled: boolean;
  /** "brain": this Brain's own skill; "system": shipped with Eve, read-only. */
  source: 'brain' | 'system';
  readonly: boolean;
  uses: number;
  last_used: number | null;
  /** Not used for a while: only a hint, nothing is switched off by itself. */
  stale: boolean;
  references: string[];
}

export interface SkillDetail extends SkillSummary {
  body: string;
  content_hash: string | null;
  /** Installed from Eve Store and not changed since (QA4-007). */
  from_store?: boolean;
}

export interface SkillInput {
  name: string;
  description: string;
  group: string;
  body: string;
  base_hash?: string | null;
}

export interface Changed {
  slug: string;
  commit: string | null;
}

export interface ImportPreview {
  name: string;
  description: string;
  group: string;
  body: string;
  references: Record<string, string>;
  /** Files of the archive that were left out (only .md text is taken). */
  skipped: string[];
  /** Why the description would be refused, or null. */
  problem: string | null;
  /** The slug the name gives; whether this Brain has a skill of it, or Eve a system one. */
  slug: string;
  exists: boolean;
  system: boolean;
}

const base = '/api/skills';
const one = (slug: string) => `${base}/${encodeURIComponent(slug)}`;

export const listSkills = () => request<SkillSummary[]>('GET', base);
export const getSkill = (slug: string) => request<SkillDetail>('GET', one(slug));
export const createSkill = (input: SkillInput) => request<Changed>('POST', base, input);
export const updateSkill = (slug: string, input: SkillInput) => request<Changed>('PUT', one(slug), input);
export const copySkill = (slug: string) => request<Changed>('POST', `${one(slug)}/copy`);
export const setSkillEnabled = (slug: string, enabled: boolean) =>
  request<Changed>('POST', `${one(slug)}/enabled`, { enabled });
export const deleteSkill = (slug: string) => request<Changed>('DELETE', one(slug));
export const exportUrl = (slug: string) => brainPath(`${one(slug)}/export`);

export function previewImport(file: File): Promise<ImportPreview> {
  return requestBytes<ImportPreview>('POST', `${base}/import/preview?name=${encodeURIComponent(file.name)}`, file);
}

/** Save a previewed skill; ``replace`` writes over this Brain's skill of the same name. */
export function confirmImport(preview: ImportPreview, replace = false): Promise<Changed & { enabled?: boolean }> {
  return request<Changed & { enabled?: boolean }>('POST', `${base}/import`, {
    name: preview.name,
    description: preview.description,
    group: preview.group,
    body: preview.body,
    references: preview.references,
    replace,
  });
}

/** Take back one change (a delete, an edit) by its commit. */
export const revertCommit = (sha: string) => request<{ commit: string }>('POST', '/api/brain/revert', { sha });
