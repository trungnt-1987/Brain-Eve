// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for /api/brains (EVE-092): the "Chọn bộ não" picker and the Brains screen.
import { request } from '../api';

export interface BrainInfo {
  id: string;
  label: string;
  position: number;
  is_default: boolean;
  /** Background work (schedules, self-learning, channel polling) is stopped. */
  paused: boolean;
  created_at: string;
}

export interface BrainList {
  brains: BrainInfo[];
  max_brains: number;
}

export function listBrains(): Promise<BrainList> {
  return request<BrainList>('GET', '/api/brains', undefined, { background: true });
}

export function createBrain(label: string): Promise<BrainInfo> {
  return request<BrainInfo>('POST', '/api/brains', { label });
}

export function renameBrain(id: string, label: string): Promise<BrainInfo> {
  return request<BrainInfo>('PATCH', `/api/brains/${id}`, { label });
}

export function pauseBrain(id: string, paused: boolean): Promise<BrainInfo> {
  return request<BrainInfo>('PATCH', `/api/brains/${id}`, { paused });
}

export function reorderBrains(ids: string[]): Promise<BrainList> {
  return request<BrainList>('PUT', '/api/brains/order', { ids });
}

export function makeDefault(id: string): Promise<BrainInfo> {
  return request<BrainInfo>('POST', `/api/brains/${id}/default`);
}

const BRAIN_PATH = /^\/b\/([a-z0-9]{8})(?=\/|$)/;

/** The Brain id at the start of a page path (``/b/<id>/chat``), or null. */
export function brainInPath(pathname: string): string | null {
  return BRAIN_PATH.exec(pathname)?.[1] ?? null;
}

/** ``pathname`` without its ``/b/<id>`` part ("/" when nothing is left). */
export function withoutBrain(pathname: string): string {
  const rest = pathname.replace(BRAIN_PATH, '');
  return rest === '' ? '/' : rest;
}

/** Open another Brain. A full page load, so nothing of the old Brain stays in memory. */
export function openBrain(id: string, screenPath: string): void {
  window.location.assign(`/b/${id}${screenPath}`);
}
