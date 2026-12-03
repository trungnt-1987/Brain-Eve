// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The small logo of a provider on the Models page (M12 D2-10, anh Trung 03/12: tiles with the
// name and the logo, so a provider is easy to recognise). Logos come from Simple Icons (CC0);
// a provider without one gets a lettermark or a plain icon. Always on a light tile, so dark
// logos stay visible in the dark theme. Decorative: the name next to it says the same.
import { MessageSquare, Network, Waypoints } from 'lucide-react';

import { LOGO_PATHS } from './logos';

const SIMPLE: Record<string, { key: string; color: string }> = {
  claude_code: { key: 'claude', color: '#D97757' },
  anthropic: { key: 'anthropic', color: '#191919' },
  anthropic_compat: { key: 'anthropic', color: '#191919' },
  deepseek: { key: 'deepseek', color: '#5786FE' },
  gemini: { key: 'gemini', color: '#8E75B2' },
  openrouter: { key: 'openrouter', color: '#6566F1' },
};

const LETTERS: Record<string, { text: string; color: string }> = {
  openai: { text: 'AI', color: '#0F172A' },
  groq: { text: 'G', color: '#F55036' },
};

export function ProviderLogo({ id, size = 'md' }: { id: string; size?: 'sm' | 'md' }) {
  const simple = SIMPLE[id];
  const path = simple ? LOGO_PATHS[simple.key] : undefined;
  let inner;
  if (simple && path) {
    inner = (
      <svg viewBox="0 0 24 24" fill={simple.color} focusable="false">
        <path d={path.d} />
      </svg>
    );
  } else if (id === 'chatgpt') {
    inner = <MessageSquare style={{ color: '#10A37F' }} />;
  } else if (id === 'openai_compat') {
    inner = <Network style={{ color: '#475569' }} />;
  } else if (LETTERS[id]) {
    const letter = LETTERS[id];
    inner = (
      <span className="md-logo-letters" style={{ color: letter.color }}>
        {letter.text}
      </span>
    );
  } else {
    inner = <Waypoints style={{ color: '#475569' }} />;
  }
  return (
    <span className={`md-logo md-logo-${size}`} aria-hidden="true">
      {inner}
    </span>
  );
}
