// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import type { ChatMessage, EngineInfo } from '../api';
import '../i18n';
import { ComposerTools, contextTokens, levelsOf, modelsOf } from './ComposerTools';

const engine: EngineInfo = {
  id: 'ollama',
  label: 'Ollama (offline)',
  default_model: 'qwen3:4b',
  context_window: 8192,
  supports_tools: true,
  offline: true,
  configured: false,
  note: null,
};

function answer(input: number, output: number): ChatMessage {
  return {
    id: 2,
    role: 'assistant',
    content: 'x',
    engine: 'ollama',
    model: null,
    input_tokens: input,
    output_tokens: output,
    tokens_estimated: false,
    status: 'complete',
    created_at: '2026-11-26T08:00:00Z',
  };
}

describe('ComposerTools', () => {
  it('names levels from the list order', () => {
    expect(levelsOf(['a'])).toEqual(['default']);
    expect(levelsOf(['a', 'b'])).toEqual(['fast', 'best']);
    expect(levelsOf(['a', 'b', 'c', 'd'])).toEqual(['fast', 'balanced', 'balanced', 'best']);
  });

  it('falls back to the default model and counts the newest answer', () => {
    expect(modelsOf(engine)).toEqual(['qwen3:4b']);
    expect(modelsOf(undefined)).toEqual([]);
    expect(contextTokens([answer(100, 20), answer(0, 0)])).toBe(120);
    expect(contextTokens([])).toBe(0);
  });

  it('marks an engine that is not set up and warns when the context is nearly full', () => {
    render(
      <ComposerTools
        engines={[engine]}
        engine="ollama"
        model=""
        onEngine={() => undefined}
        onModel={() => undefined}
        used={7800}
        disabled={false}
        locale="vi-VN"
      />,
    );
    expect(screen.getByRole('combobox', { name: 'Engine' })).toHaveAttribute(
      'title',
      'Ollama (offline) · chưa cấu hình',
    );
    // One model only: the level menu cannot open.
    expect(screen.getByRole('combobox', { name: 'Mức model' })).toBeDisabled();
    const ring = screen.getByRole('img', { name: /\(95%\)/ });
    expect(ring).toHaveClass('cx-ring-high');
  });
});
