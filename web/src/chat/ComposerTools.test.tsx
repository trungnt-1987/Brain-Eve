// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import type { ChatMessage, ProviderInfo } from '../api';
import '../i18n';
import { ComposerTools, contextTokens, type Effort, modelsOf, prettyModel, rowName } from './ComposerTools';

const ollama: ProviderInfo = {
  id: 'ollama',
  label: 'Ollama (offline)',
  default_model: 'qwen3:4b',
  context_window: 8192,
  supports_tools: true,
  offline: true,
  configured: false,
  note: null,
};

const anthropic: ProviderInfo = {
  id: 'anthropic',
  label: 'Anthropic API',
  default_model: 'claude-opus-5-5',
  context_window: 1000000,
  supports_tools: true,
  offline: false,
  configured: true,
  note: null,
  models: ['claude-haiku-5-5', 'claude-sonnet-5-5', 'claude-opus-5-5'],
  effort: true,
};

const openai: ProviderInfo = {
  id: 'openai',
  label: 'OpenAI',
  default_model: 'gpt-5',
  context_window: 128000,
  supports_tools: true,
  offline: false,
  configured: true,
  note: null,
  models: ['gpt-5-mini', 'gpt-5'],
};

function answer(input: number, output: number): ChatMessage {
  return {
    id: 2,
    role: 'assistant',
    content: 'x',
    provider: 'ollama',
    model: null,
    input_tokens: input,
    output_tokens: output,
    tokens_estimated: false,
    status: 'complete',
    created_at: '2026-11-26T08:00:00Z',
  };
}

function setup(over: Partial<Parameters<typeof ComposerTools>[0]> = {}) {
  const onPick = vi.fn();
  const onEffort = vi.fn();
  render(
    <ComposerTools
      providers={[anthropic, openai, ollama]}
      defaultProvider="anthropic"
      provider="anthropic"
      model=""
      onPick={onPick}
      effort={'medium' as Effort}
      onEffort={onEffort}
      used={0}
      disabled={false}
      locale="vi-VN"
      {...over}
    />,
  );
  return { onPick, onEffort };
}

describe('ComposerTools', () => {
  it('names models shortly and counts the newest answer', () => {
    expect(prettyModel('claude-opus-5-5')).toBe('Opus 5.5');
    expect(prettyModel('claude-haiku-4-5-20251001')).toBe('Haiku 4.5');
    expect(prettyModel('gpt-5-mini')).toBe('GPT-5 mini');
    expect(prettyModel('gemini-2.5-flash')).toBe('Gemini 2.5 flash');
    expect(prettyModel('openrouter/auto')).toBe('Auto');
    expect(rowName('claude-sonnet-5-5')).toBe('sonnet-5-5');
    expect(modelsOf(ollama)).toEqual(['qwen3:4b']);
    expect(modelsOf(undefined)).toEqual([]);
    expect(contextTokens([answer(100, 20), answer(0, 0)])).toBe(120);
    expect(contextTokens([])).toBe(0);
  });

  it('lists the models of configured providers, searches them and picks one', async () => {
    const user = userEvent.setup();
    const { onPick } = setup();
    // A chat with a card of its own carries the pin (EVE-100, D2).
    const chip = screen.getByRole('button', { name: 'Model: Opus 5.5, ghim riêng cho cuộc trò chuyện này' });
    await user.click(chip);
    const pop = screen.getByRole('dialog', { name: 'Chọn model' });
    // Providers without a key are not listed; the current provider is unfolded with a tick on its model.
    expect(within(pop).queryByText(/Ollama/)).not.toBeInTheDocument();
    expect(within(pop).getByRole('button', { name: 'opus-5-5' })).toHaveAttribute('aria-current', 'true');
    expect(within(pop).getByText('MAIN')).toHaveAttribute('title', 'MAIN: trả lời trước theo Thứ tự dùng');
    expect(within(pop).getByRole('button', { name: /Theo thứ tự Models/ })).not.toHaveAttribute('aria-current');
    expect(within(pop).queryByRole('button', { name: /5-mini/ })).not.toBeInTheDocument();

    await user.type(within(pop).getByRole('searchbox', { name: 'Tìm model...' }), 'mini');
    await user.click(within(pop).getByRole('button', { name: /5-mini/ }));
    expect(onPick).toHaveBeenCalledWith('openai', 'gpt-5-mini');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    await user.click(chip);
    await user.type(screen.getByRole('searchbox'), 'zzz');
    expect(screen.getByText('Không có model khớp.')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(chip).toHaveFocus();
  });

  it('picking the default model stores no model and a pin marks a chat model', async () => {
    const user = userEvent.setup();
    const { onPick } = setup({ model: 'claude-haiku-5-5' });
    await user.click(screen.getByRole('button', { name: 'Model: Haiku 5.5, ghim riêng cho cuộc trò chuyện này' }));
    await user.click(screen.getByRole('button', { name: 'opus-5-5' }));
    expect(onPick).toHaveBeenCalledWith('anthropic', '');
  });

  it('follows the order of the Models page until a model is picked for the chat', async () => {
    const user = userEvent.setup();
    const { onPick } = setup({ provider: '' });
    // MAIN answers first: its model shows, without a pin.
    const chip = screen.getByRole('button', { name: 'Model: Opus 5.5' });
    await user.click(chip);
    const order = screen.getByRole('button', { name: /Theo thứ tự Models/ });
    expect(order).toHaveAttribute('aria-current', 'true');
    expect(order).toHaveTextContent('MAIN: Anthropic API · opus-5-5');
    expect(screen.getByRole('button', { name: 'opus-5-5' })).not.toHaveAttribute('aria-current');
    await user.click(screen.getByRole('button', { name: 'opus-5-5' }));
    expect(onPick).toHaveBeenLastCalledWith('anthropic', '');
    await user.click(chip);
    await user.click(screen.getByRole('button', { name: /Theo thứ tự Models/ }));
    expect(onPick).toHaveBeenLastCalledWith('', '');
  });

  it("names an assistant's own Model while the chat picked none (QA5-005)", () => {
    // MAIN is Anthropic, the assistant runs gpt-5-mini on OpenAI: that Model answers.
    setup({ provider: '', own: { provider: 'openai', model: 'gpt-5-mini' } });
    expect(screen.getByRole('button', { name: 'Model: GPT-5 mini' })).toBeInTheDocument();
    cleanup();
    // The chat's own pick wins over the assistant's Model.
    setup({ provider: 'anthropic', model: 'claude-haiku-5-5', own: { provider: 'openai', model: 'gpt-5-mini' } });
    expect(screen.getByRole('button', { name: /Model: Haiku 5.5/ })).toBeInTheDocument();
    cleanup();
    // An assistant whose card is not connected: the order of use answers, so MAIN shows.
    setup({ provider: '', own: { provider: 'ollama', model: 'qwen3:4b' } });
    expect(screen.getByRole('button', { name: 'Model: Opus 5.5' })).toBeInTheDocument();
  });

  it('names no Model while none is connected (QA2-015)', () => {
    setup({ provider: '', providers: [{ ...anthropic, configured: false }, ollama] });
    expect(screen.getByRole('button', { name: 'Model: Chưa kết nối Model' })).toBeInTheDocument();
  });

  it("starts the Effort chip at the card's level and can go back to it", async () => {
    const user = userEvent.setup();
    const { onEffort } = setup({ provider: '', effort: null, providers: [{ ...anthropic, card_effort: 'high' }, openai] });
    await user.click(screen.getByRole('button', { name: 'Mức suy nghĩ: Cao' }));
    expect(screen.getByText('Theo thẻ: Cao')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    // A level picked for this chat wins until "Dùng mức của thẻ".
    cleanup();
    const picked = setup({ provider: '', effort: 'low', providers: [{ ...anthropic, card_effort: 'high' }, openai] });
    await user.click(screen.getByRole('button', { name: 'Mức suy nghĩ: Nhẹ' }));
    await user.click(screen.getByRole('button', { name: 'Dùng mức của thẻ' }));
    expect(picked.onEffort).toHaveBeenCalledWith(null);
    expect(onEffort).not.toHaveBeenCalled();
  });

  it('sets the thinking level with the Effort slider', async () => {
    const user = userEvent.setup();
    const { onEffort } = setup();
    await user.click(screen.getByRole('button', { name: 'Mức suy nghĩ: Vừa' }));
    const pop = screen.getByRole('dialog', { name: 'Mức suy nghĩ' });
    expect(within(pop).getByText('Khuyên dùng')).toBeInTheDocument();
    const slider = within(pop).getByRole('slider', { name: 'Mức suy nghĩ' });
    expect(slider).toHaveAttribute('aria-valuetext', 'Vừa');
    fireEvent.change(slider, { target: { value: '5' } });
    expect(onEffort).toHaveBeenCalledWith('ultra');
  });

  it('says when an provider takes no thinking level and warns when the context is nearly full', async () => {
    const user = userEvent.setup();
    setup({ provider: 'openai', used: 121600 });
    const chip = screen.getByRole('button', { name: 'Mức suy nghĩ: Vừa' });
    await user.click(chip);
    expect(screen.queryByRole('slider')).not.toBeInTheDocument();
    expect(screen.getByText(/OpenAI chưa nhận mức suy nghĩ/)).toBeInTheDocument();
    // Escape closes it even though nothing inside could take the focus.
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(chip).toHaveFocus();
    const ring = screen.getByRole('img', { name: /\(95%\)/ });
    expect(ring).toHaveClass('cx-ring-high');
  });

  it('cannot open while Eve is answering', () => {
    setup({ disabled: true, provider: '' });
    expect(screen.getByRole('button', { name: 'Model: Opus 5.5' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Mức suy nghĩ: Vừa' })).toBeDisabled();
  });
});
