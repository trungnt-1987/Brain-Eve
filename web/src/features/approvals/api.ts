// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client of the shared approval queue ("Phê duyệt", v0.0.3 Đợt 3, 3A). Owner only.
import { request } from '../../api';

export type ApprovalKind = 'action' | 'plan' | 'question';
export type Decision = 'approve' | 'request_changes' | 'reject' | 'revoke';

export interface Approval {
  id: string;
  source: string;
  source_label: string;
  kind: ApprovalKind;
  ref: string;
  title: string;
  summary: string;
  tool: string | null;
  arguments_preview: string;
  context: Record<string, unknown>;
  untrusted: boolean;
  status: string;
  note: string;
  result: string;
  decided_by: string | null;
  decided_at: string | null;
  created_at: string;
  expires_at: string | null;
}

export interface ApprovalList {
  items: Approval[];
  pending: number;
}

/** How often the number on the button is read again while the page is visible. */
export const COUNT_POLL_MS = 30_000;

export const approvalsCount = () =>
  request<{ pending: number }>('GET', '/api/approvals/count', undefined, { background: true });

export const listApprovals = (which: 'pending' | 'done') =>
  request<ApprovalList>('GET', `/api/approvals?which=${which}`);

/** A fresh key per click: the same click sent twice is answered the same, never run twice. */
export function newClickKey(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

export const decideApproval = (id: string, decision: Decision, note = '', key = newClickKey()) =>
  request<Approval>('POST', `/api/approvals/${id}/decide`, { decision, note, idempotency_key: key });

/** Lets the page tell the button that the count changed. */
export const APPROVALS_CHANGED = 'eve:approvals-changed';
