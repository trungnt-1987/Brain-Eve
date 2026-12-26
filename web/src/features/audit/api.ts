// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Calls of the security-audit panel (v0.0.3 2F): code uploaded as a .zip into a workspace
// outside the Brain (/api/audit/workspaces), and the shared sandbox's state (/api/sandbox/status).
// Owner only on the server.
import { request, requestBytes } from '../../api';

export interface AuditWorkspace {
  id: string;
  /** The repository name taken from the .zip (its top folder or file name). */
  name: string;
  files: number;
  bytes: number;
  /** Unix seconds. */
  created: number;
  /** Unix seconds: the workspace is deleted by itself after this. */
  expires: number;
}

/** The Model of the delegated audit roles (hunter, verifier); null = the order of use. */
export interface DelegateModel {
  provider: string | null;
  model: string | null;
}

export interface AuditWorkspaces {
  workspaces: AuditWorkspace[];
  max_upload_bytes: number;
  keep_days: number;
  max_workspaces: number;
  delegate: DelegateModel;
}

export interface UploadResult extends AuditWorkspace {
  /** The oldest uploads removed to stay under the cap. */
  removed: string[];
}

export interface SandboxStatus {
  ok: boolean;
  /** Why it does not answer, when ok is false. */
  detail: string;
  /** The same as a code with a sentence in each language (``sandbox.reasons``). */
  reason?: string;
  python: string;
  node: string;
  slots: number;
  busy: number;
  max_timeout: number;
  /** Always false: the sandbox has no network. */
  network: boolean;
}

const base = '/api/audit/workspaces';

export const listWorkspaces = () => request<AuditWorkspaces>('GET', base);

export function uploadWorkspace(file: File, signal?: AbortSignal): Promise<UploadResult> {
  return requestBytes<UploadResult>(
    'POST',
    `${base}?name=${encodeURIComponent(file.name)}`,
    file,
    signal,
    'application/zip',
  );
}

export const deleteWorkspace = (id: string) => request<undefined>('DELETE', `${base}/${encodeURIComponent(id)}`);

export const saveDelegateModel = (pick: DelegateModel) => request<DelegateModel>('PUT', '/api/audit/settings', pick);

export const sandboxStatus = () => request<SandboxStatus>('GET', '/api/sandbox/status');
