// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Eve Store's calls (v0.1.24): /api/store. A pack is opened (a preview that writes nothing)
// and installed with the digest the preview showed.
import { request } from '../../api';

export interface Localized {
  vi: string;
  en: string;
}

export interface StoreItem {
  id: string;
  kind: 'agent' | 'skill';
  name: Localized;
  description: Localized;
  category: string;
  version: string;
  /** "code": the pack carries scripts (its skills arrive switched off). */
  tier: 'data' | 'code';
  license: string;
  author: { name: string; url: string };
  homepage: string;
  count: number;
  featured: boolean;
  size: number;
  installed: { version: string } | null;
  update: boolean;
  /** Not in the copy inside Eve, and the online catalog does not answer: cannot install now. */
  online_only?: boolean;
}

export interface StoreListing {
  /** "online": the project's repository answered; "bundled": the copy inside Eve. */
  source: 'online' | 'bundled';
  updated: string;
  error: string;
  items: StoreItem[];
}

export interface PlanAgent {
  slug: string;
  name: string;
  role: string;
  state: 'new' | 'mine' | 'conflict';
}

export interface PlanSkill {
  slug: string;
  name: string;
  description: string;
  scripts: string[];
  files: number;
  state: 'new' | 'mine' | 'conflict';
}

export interface StorePlan {
  id: string;
  kind: 'agent' | 'skill';
  version: string;
  tier: 'data' | 'code';
  sha256: string;
  size: number;
  license: string;
  license_text: string;
  notice: string;
  agents: PlanAgent[];
  skills: PlanSkill[];
  code_files: string[];
  skipped_files: number;
  installed_version: string | null;
}

export interface InstallResult {
  id: string;
  version: string;
  update: boolean;
  commit: string | null;
  agents: string[];
  skills: string[];
  switched_off: string[];
  skipped: { slug: string; kind: string }[];
}

export interface RemoveResult {
  id: string;
  removed: string[];
  kept: { slug: string; why: string }[];
  /** One commit for each thing deleted, in that order. */
  commits?: string[];
}

const item = (id: string) => `/api/store/items/${encodeURIComponent(id)}`;

export const getStore = (refresh = false) =>
  request<StoreListing>('GET', refresh ? '/api/store?refresh=true' : '/api/store');
export const getPlan = (id: string) => request<StorePlan>('GET', item(id));
/** The text of one file of a pack, read before installing (SEC-01). */
export const getContent = (id: string, path: string) =>
  request<{ path: string; text: string; sha256: string }>(
    'GET',
    `${item(id)}/content?path=${encodeURIComponent(path)}`,
  );
export const installItem = (id: string, sha256: string) =>
  request<InstallResult>('POST', `${item(id)}/install`, { sha256 });
export const removeItem = (id: string) => request<RemoveResult>('DELETE', item(id));
/** Take back one change by its commit (the same route as the Kỹ năng page). */
export const revertCommit = (sha: string) => request<{ commit: string }>('POST', '/api/brain/revert', { sha });
