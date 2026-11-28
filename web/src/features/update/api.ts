// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Hệ thống > Cập nhật (M9 PR11a, round 13). What the server runs and what the host updater found
// (ADR 0013). Eve itself never asks GitHub: "Kiểm tra lại" only leaves a request for the updater.
import { request } from '../../api';

export type SectionKind = 'features' | 'fixes' | 'security' | 'notes' | 'other';

export interface ReleaseItem {
  title: string;
  summary: string;
}

export interface ReleaseSection {
  kind: SectionKind;
  title: string;
  items: ReleaseItem[];
}

export interface Release {
  tag: string;
  version: string;
  commit: string;
  date: string | null;
  /** Database changes between the server's checkout and this release; null when unknown. */
  migrations: number | null;
  sections: ReleaseSection[];
}

export interface UpdateInfo {
  installed: boolean;
  problem: 'unreadable' | 'too_large' | null;
  running: { version: string; commit: string | null; built_at: string | null; tag: string | null };
  checked_at: string | null;
  check_ok: boolean | null;
  check_error: string | null;
  latest: Release | null;
  available: boolean;
  newer: Release[];
  earlier: Release[];
  /** The server is further behind than the list goes: older new versions are left out. */
  more_newer: boolean;
  pending_check: boolean;
  can_check: boolean;
}

export interface UpdateBrief {
  available: boolean;
  version: string | null;
}

/** ``background``: a poll of the page, not something the owner did (no activity, review N9). */
export function getUpdate(background = false): Promise<UpdateInfo> {
  return request<UpdateInfo>('GET', '/api/system/update', undefined, background ? { background: true } : undefined);
}

export function getUpdateBrief(): Promise<UpdateBrief> {
  return request<UpdateBrief>('GET', '/api/system/update/brief', undefined, { background: true });
}

export function checkAgain(): Promise<{ id: string; made: boolean }> {
  return request<{ id: string; made: boolean }>('POST', '/api/system/update/check');
}

/** Fired after the Update page learned something new, so the menu's red dot follows at once. */
export const UPDATE_EVENT = 'eve-update-changed';

export function announceUpdate(brief: UpdateBrief): void {
  window.dispatchEvent(new CustomEvent<UpdateBrief>(UPDATE_EVENT, { detail: brief }));
}
