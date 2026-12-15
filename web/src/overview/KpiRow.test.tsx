// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';

import '../i18n';
import type { ProviderInfo } from '../api';
import { channel } from './fixtures';
import type { OverviewData, Source } from './data';
import { KpiRow } from './KpiRow';

const provider = (id: string, label: string): ProviderInfo => ({
  id,
  label,
  default_model: `${id}-model`,
  context_window: 1000,
  supports_tools: false,
  offline: false,
  configured: true,
  note: null,
});

function show(data: OverviewData, loaded: Source[], failed: Source[] = []) {
  render(
    <MemoryRouter>
      <KpiRow data={data} now={new Date()} loaded={new Set(loaded)} failed={new Set(failed)} />
    </MemoryRouter>,
  );
  const card = (name: string) => screen.getByRole('link', { name: new RegExp(name) });
  return { card };
}

describe('KpiRow', () => {
  it('counts channels switched on and names the backup Model', () => {
    const { card } = show(
      {
        channels: [
          channel('telegram', 'Telegram'),
          channel('zalo_oa', 'Zalo OA', { enabled: false }),
        ],
        providers: {
          default: 'claude',
          order: ['claude', 'ollama'],
          providers: [provider('claude', 'Claude'), provider('ollama', 'Ollama')],
        },
      },
      ['channels', 'providers'],
    );
    expect(within(card('Kênh đang bật')).getByText('1/2')).toBeInTheDocument();
    expect(card('Kênh đang bật')).toHaveAttribute('href', '/channels');
    expect(within(card('Model chính')).getByText('Claude')).toBeInTheDocument();
    expect(within(card('Model chính')).getByText('Dự phòng: Ollama')).toBeInTheDocument();
  });

  it('shows a dash and says so when a source failed', () => {
    const { card } = show({}, [], ['jobs', 'providers']);
    expect(within(card('Nhắc hẹn hôm nay')).getByText('–')).toBeInTheDocument();
    expect(within(card('Nhắc hẹn hôm nay')).getByText('Chưa tải được')).toBeInTheDocument();
    expect(within(card('Model chính')).getByText('Chưa tải được')).toBeInTheDocument();
  });

  it('has nothing waiting when every list is empty', () => {
    const { card } = show({ channels: [], unread: 0, proposals: [], board: undefined, jobs: [] }, [
      'channels',
      'unread',
      'proposals',
      'jobs',
    ]);
    expect(within(card('Việc cần xử lý')).getByText('0')).toBeInTheDocument();
    expect(within(card('Việc cần xử lý')).getByText('Không có việc tồn')).toBeInTheDocument();
  });
});
