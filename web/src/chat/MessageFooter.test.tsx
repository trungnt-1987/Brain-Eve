// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';

import '../i18n';
import type { ChatMessage } from '../api';
import i18n from '../i18n';
import { MessageError, MessageFooter, MessageReroute } from './MessageFooter';

const BASE: ChatMessage = {
  id: 1,
  role: 'assistant',
  content: '',
  provider: 'anthropic',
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

  it('says that a tool stopped while it ran may have done its work', () => {
    both({
      ...BASE,
      status: 'cancelled',
      meta: {
        tools: [
          { name: 'web_fetch', status: 'ok' },
          { name: 'm__mail__send', status: 'stopped' },
        ],
      },
    });
    expect(screen.getByRole('note')).toHaveTextContent('Đã dừng khi công cụ "m__mail__send" đang chạy');
  });

  it('says why an answer failed and shows its status', () => {
    const { container } = both({ ...BASE, meta: { error: 'provider_unavailable' } });
    expect(screen.getByRole('note')).toHaveTextContent('Model này chưa được kết nối: chưa có khoá API hoặc địa chỉ.');
    expect(container.querySelector('footer')).toHaveTextContent(/^lỗi$/);
  });

  it('says why a card failed and shows the provider reason instead of a bare "lỗi" (M12)', () => {
    const { container } = both({
      ...BASE,
      provider: 'chatgpt',
      meta: {
        error: 'provider_error',
        error_kind: 'model',
        error_status: 400,
        error_detail: "The 'gpt-5.4' model is not supported when using Codex with a ChatGPT account.",
      },
    });
    expect(screen.getByRole('note')).toHaveTextContent('Tài khoản này không được dùng Model đã chọn');
    expect(screen.getByTestId('msg-reason-detail')).toHaveTextContent(
      "Lý do (HTTP 400): The 'gpt-5.4' model is not supported",
    );
    expect(container.querySelector('footer')).toBeNull();
  });

  it('shows the HTTP status alone when the provider gave no words, and ignores a strange kind', () => {
    both({ ...BASE, meta: { error: 'provider_error', error_kind: 'weird', error_status: 503 } });
    expect(screen.getByRole('note')).toHaveTextContent('Model báo lỗi');
    expect(screen.getByTestId('msg-reason-detail')).toHaveTextContent('Lý do: Model trả về HTTP 503');
  });

  it('falls back to a general reason for failures saved before the code was kept', () => {
    both(BASE);
    expect(screen.getByRole('note')).toHaveTextContent('Model báo lỗi');
  });

  it('shows nothing under a complete answer, not even model or tokens', () => {
    const { container } = both({
      ...BASE,
      content: 'Xin chào',
      model: 'claude-x',
      input_tokens: 12,
      output_tokens: 3,
      status: 'complete',
    });
    expect(screen.queryByRole('note')).toBeNull();
    expect(container.querySelector('footer')).toBeNull();
  });

  it('says which card answered instead and why (EVE-100)', () => {
    render(
      <MessageReroute
        message={{
          ...BASE,
          status: 'complete',
          meta: {
            reroute: [
              { from: 'claude_code', to: 'anthropic', model: null, reason: 'limit' },
              { from: 'anthropic', to: 'deepseek', model: 'deepseek-flash', reason: 'strange' },
            ],
          },
        }}
        labels={{ claude_code: 'Claude Code', anthropic: 'Anthropic API' }}
      />,
    );
    const lines = screen.getAllByRole('note');
    expect(lines[0]).toHaveTextContent('Đang dùng Anthropic API vì Claude Code hết lượt.');
    // an unknown reason and an unknown card still read as a sentence
    expect(lines[1]).toHaveTextContent('Đang dùng deepseek thay cho Anthropic API.');
  });
});
