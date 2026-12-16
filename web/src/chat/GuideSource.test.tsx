// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { beforeEach, describe, expect, it } from 'vitest';

import type { ChatMessage } from '../api';
import i18n from '../i18n';
import { ContextPanel } from './ContextPanel';
import { MessageView } from './MessageView';

const GUIDE = [{ file: '03-cai-dat', title: 'Cài đặt Eve', headings: ['Cài bằng một lệnh'] }];
const ANSWER = {
  id: 7,
  role: 'assistant',
  content: 'Chạy một lệnh.',
  created_at: '2026-12-11T01:00:00Z',
  meta: { help: GUIDE },
} as unknown as ChatMessage;

beforeEach(async () => {
  await i18n.changeLanguage('vi');
  localStorage.clear();
});

describe('guide line and tool label', () => {
  it('can be switched off from the side panel and back on', async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <MessageView message={ANSWER} locale="vi" busy={false} />
        <ContextPanel
          chat={null}
          context={[]}
          guides={GUIDE}
          tools={[{ name: 'eve_help', count: 1, failed: 0 }]}
          toolMode="safe"
          onToolMode={() => undefined}
          toolsEnabled
          provider={undefined}
          messageCount={2}
          busy={false}
          locale="vi"
        />
      </MemoryRouter>,
    );
    expect(screen.getByText('Theo hướng dẫn: Cài đặt Eve')).toBeInTheDocument();
    expect(screen.getByText('Eve đã tra tài liệu hướng dẫn')).toBeInTheDocument();
    const box = screen.getByRole('checkbox', { name: /Hiện dòng "Theo hướng dẫn"/ });
    await user.click(box);
    expect(screen.queryByText('Theo hướng dẫn: Cài đặt Eve')).toBeNull();
    expect(localStorage.getItem('eve.chat.guideSource')).toBe('off');
    await user.click(box);
    expect(screen.getByText('Theo hướng dẫn: Cài đặt Eve')).toBeInTheDocument();
  });

  it('shows only soft dots, no words, while the guide tool runs (v0.1.13)', () => {
    render(
      <MessageView
        message={{ ...ANSWER, id: 0, content: '' }}
        locale="vi"
        busy
        live={{
          tools: [{ id: '1', name: 'eve_help', status: null, preview: '' }],
          compacting: false,
          context: [],
        }}
      />,
    );
    expect(screen.queryByText('Eve đang tra tài liệu hướng dẫn…')).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveClass('cx-typing');
  });
});
