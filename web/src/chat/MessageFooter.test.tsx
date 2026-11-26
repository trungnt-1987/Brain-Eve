// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';

import '../i18n';
import type { ChatMessage } from '../api';
import i18n from '../i18n';
import { MessageError, MessageFooter } from './MessageFooter';

const BASE: ChatMessage = {
  id: 1,
  role: 'assistant',
  content: '',
  engine: 'anthropic',
  model: null,
  input_tokens: 0,
  output_tokens: 0,
  tokens_estimated: false,
  status: 'error',
  meta: null,
  created_at: '2026-11-26T02:00:00Z',
};

function both(message: ChatMessage) {
  return render(
    <article>
      <MessageError message={message} />
      <MessageFooter message={message} />
    </article>,
  );
}

describe('MessageFooter and MessageError', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('vi');
  });

  it('says why an answer failed and leaves out the empty model and tokens', () => {
    const { container } = both({ ...BASE, meta: { error: 'engine_unavailable' } });
    expect(screen.getByRole('note')).toHaveTextContent('Engine này chưa được cấu hình khoá API hoặc địa chỉ.');
    expect(container.querySelector('footer')).toHaveTextContent(/^lỗi$/);
  });

  it('falls back to a general reason for failures saved before the code was kept', () => {
    both(BASE);
    expect(screen.getByRole('note')).toHaveTextContent('Engine báo lỗi');
  });

  it('shows model and tokens for a normal answer, without a reason', () => {
    const { container } = both({
      ...BASE,
      content: 'Xin chào',
      model: 'claude-x',
      input_tokens: 12,
      output_tokens: 3,
      status: 'complete',
    });
    expect(screen.queryByRole('note')).toBeNull();
    expect(container.querySelector('footer')).toHaveTextContent('claude-x · 12+3 tokens');
  });
});
