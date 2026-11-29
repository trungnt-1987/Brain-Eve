// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Sample answers of the APIs the Overview reads, shared by its tests and the preview.
import type { ChannelInfo } from '../features/channels/api';
import type { Job } from '../features/tasks/api';

export function at(hours: number, minutes = 0, base = new Date()): string {
  const d = new Date(base);
  d.setHours(hours, minutes, 0, 0);
  return d.toISOString();
}

export function job(id: string, name: string, patch: Partial<Job> = {}): Job {
  return {
    id,
    name,
    schedule_kind: 'cron',
    cron: '0 8 * * *',
    run_at: null,
    interval_minutes: null,
    timezone: 'Asia/Ho_Chi_Minh',
    action: 'remind',
    payload: name,
    provider: null,
    enabled: true,
    next_run_at: null,
    last_run_at: null,
    last_status: null,
    last_error: null,
    run_count: 0,
    project_id: null,
    created_at: '2026-11-20T01:00:00Z',
    ...patch,
  };
}

export function channel(id: string, label: string, patch: Partial<ChannelInfo> = {}): ChannelInfo {
  return {
    id,
    label,
    available: true,
    unavailable_reason: '',
    enabled: true,
    auto_webhook: true,
    polling: true,
    can_check: true,
    needs_risk_ack: false,
    secrets: [`channel.${id}.bot_token`],
    missing_secrets: [],
    webhook_set: null,
    owner_bound: true,
    owner_label: 'Trung',
    pairing_active: false,
    webhook_path: `/webhooks/ch/${id}/x`,
    webhook_url: null,
    received_count: 12,
    rejected_count: 0,
    last_received_at: '2026-11-26T02:10:00Z',
    poll_failures: 0,
    ...patch,
  };
}
