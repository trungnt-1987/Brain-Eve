// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { request } from '../../api';

export const PERIODS = [
  'today',
  'yesterday',
  'this_week',
  'last_week',
  'this_month',
  'last_month',
  'last_3_months',
  'this_year',
] as const;
export const GROUPS = ['model', 'provider', 'assistant', 'chat', 'source'] as const;
export type Period = (typeof PERIODS)[number];
export type Group = (typeof GROUPS)[number];

export interface UsageRow {
  key: string;
  label: string | null;
  input: number;
  output: number;
  turns: number;
  estimated: boolean;
}

export interface UsageReport {
  period: Period;
  group: Group;
  totals: { input: number; output: number; turns: number; estimated: boolean };
  delta_pct: number | null;
  rows: UsageRow[];
  series: { day: string; input: number; output: number; turns: number }[];
  sources: Record<string, UsageRow | { key: string; total: number; turns: number }>;
  missing: string[];
  truncated: boolean;
}

export function getUsage(period: Period, group: Group): Promise<UsageReport> {
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
  const query = new URLSearchParams({ period, group, tz });
  return request<UsageReport>('GET', `/api/usage?${query.toString()}`);
}
