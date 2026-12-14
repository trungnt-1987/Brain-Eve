// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { ChatMessage } from '../api';
import i18n from '../i18n';
import { MessageView } from './MessageView';

const ANSWER = {
  id: 7,
  role: 'assistant',
  status: 'complete',
  content: 'Xong rồi.',
  created_at: '2026-12-11T01:00:00Z',
  meta: {},
} as unknown as ChatMessage;
const MINE = { ...ANSWER, id: 6, role: 'user', content: 'Làm giúp tôi.' } as unknown as ChatMessage;
const LOOK = { assistant: <i data-testid="av-a" />, assistantName: 'Trợ lý Mai', owner: <i data-testid="av-o" /> };

beforeEach(async () => {
  await i18n.changeLanguage('vi');
});

describe('bubbles in a Cộng sự chat', () => {
  it('names the assistant instead of Eve and shows both pictures', () => {
    render(
      <MemoryRouter>
        <MessageView message={ANSWER} locale="vi" busy={false} look={LOOK} />
        <MessageView message={MINE} locale="vi" busy={false} look={LOOK} />
      </MemoryRouter>,
    );
    expect(screen.getByText('Trợ lý Mai')).toBeInTheDocument();
    expect(screen.queryByText('Eve')).toBeNull();
    expect(screen.getByTestId('av-a')).toBeInTheDocument();
    expect(screen.getByTestId('av-o')).toBeInTheDocument();
  });

  it('opens the six emoji from the corner thumbs-up and sends the pick', async () => {
    const user = userEvent.setup();
    const onReact = vi.fn();
    render(
      <MemoryRouter>
        <MessageView
          message={ANSWER}
          locale="vi"
          busy={false}
          look={LOOK}
          resonance={{
            choices: ['👍', '❤️', '😆', '😮', '😢', '😡'],
            onReact,
            onFeedback: () => undefined,
          }}
        />
      </MemoryRouter>,
    );
    await user.click(screen.getByRole('button', { name: 'Bày tỏ cảm xúc' }));
    await user.click(screen.getByRole('button', { name: /❤️/ }));
    expect(onReact).toHaveBeenCalledWith('❤️');
  });

  it('puts "Theo đuổi tin này" among the hover icons of the owner message', async () => {
    const user = userEvent.setup();
    const onPursue = vi.fn(() => Promise.resolve({ id: 3, title: 'Mục tiêu A' } as never));
    render(
      <MemoryRouter>
        <MessageView message={MINE} locale="vi" busy={false} look={LOOK} pursue={{ onPursue }} />
      </MemoryRouter>,
    );
    await user.click(screen.getByRole('button', { name: /Theo đuổi tin này/ }));
    expect(onPursue).toHaveBeenCalled();
  });
});
