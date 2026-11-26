// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The row under the chat box, bottom right (feedback 26/11): which engine answers, the model
// level (fast to strongest) and a ring showing how full the chat's context is.
//
// Each menu is a native <select> laid over a custom face: the face shows a short label, the
// select keeps keyboard, screen reader and phone pickers working as the platform does.
import { ChevronDown } from 'lucide-react';
import { useTranslation } from 'react-i18next';

import type { ChatMessage, EngineInfo } from '../api';

export type Level = 'fast' | 'balanced' | 'best' | 'default';

/** Name of each model's level, from the list order (fastest first). */
export function levelsOf(models: readonly string[]): Level[] {
  if (models.length <= 1) return models.map(() => 'default');
  return models.map((_, i) => {
    if (i === 0) return 'fast';
    if (i === models.length - 1) return 'best';
    return 'balanced';
  });
}

/** Models an engine offers; the default model when the server sends no list. */
export function modelsOf(engine: EngineInfo | undefined): string[] {
  if (!engine) return [];
  return engine.models && engine.models.length > 0 ? engine.models : [engine.default_model];
}

/** Tokens the chat holds now: what the newest answer read plus what it wrote. */
export function contextTokens(messages: readonly ChatMessage[]): number {
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const m = messages[i];
    if (m?.role === 'assistant' && (m.input_tokens || m.output_tokens)) {
      return m.input_tokens + m.output_tokens;
    }
  }
  return 0;
}

interface Props {
  engines: EngineInfo[];
  engine: string;
  model: string;
  onEngine: (id: string) => void;
  onModel: (model: string) => void;
  used: number;
  disabled: boolean;
  locale: string;
}

export function ComposerTools({ engines, engine, model, onEngine, onModel, used, disabled, locale }: Props) {
  const { t } = useTranslation();
  const current = engines.find((e) => e.id === engine);
  const models = modelsOf(current);
  const levels = levelsOf(models);
  const chosen = model && models.includes(model) ? model : (current?.default_model ?? '');
  const chosenLevel = levels[models.indexOf(chosen)] ?? 'default';

  return (
    <div className="cx-tools-row">
      <span className="cx-pick" data-disabled={disabled || undefined}>
        <span className="cx-pick-face" aria-hidden="true">
          <span className={`cx-dot${current?.configured ? ' ready' : ''}`} />
          <span className="cx-pick-text">{current?.label ?? t('chat.engine')}</span>
          <ChevronDown />
        </span>
        <select
          aria-label={t('chat.engine')}
          title={current ? `${current.label} · ${current.configured ? t('chat.engineReady') : t('chat.notConfigured')}` : undefined}
          value={engine}
          onChange={(e) => onEngine(e.target.value)}
          disabled={disabled}
        >
          {engines.map((e) => (
            <option key={e.id} value={e.id} disabled={!e.configured}>
              {e.label}
              {e.configured ? '' : ` (${t('chat.notConfigured')})`}
            </option>
          ))}
        </select>
      </span>

      <span className="cx-pick" data-disabled={disabled || models.length <= 1 || undefined}>
        <span className="cx-pick-face" aria-hidden="true">
          <span className="cx-pick-text">{t(`chat.levels.${chosenLevel}`)}</span>
          <ChevronDown />
        </span>
        <select
          aria-label={t('chat.level')}
          title={chosen}
          value={chosen}
          onChange={(e) => onModel(e.target.value)}
          disabled={disabled || models.length <= 1}
        >
          {models.map((m, i) => (
            <option key={m} value={m}>
              {t(`chat.levels.${levels[i] ?? 'default'}`)} · {m}
            </option>
          ))}
        </select>
      </span>

      <TokenRing used={used} total={current?.context_window ?? 0} locale={locale} />
    </div>
  );
}

function TokenRing({ used, total, locale }: { used: number; total: number; locale: string }) {
  const { t } = useTranslation();
  const known = total > 0 && used > 0;
  const ratio = known ? Math.min(1, used / total) : 0;
  const compact = new Intl.NumberFormat(locale, { notation: 'compact', maximumFractionDigits: 1 });
  const label = known
    ? t('chat.tokenRing', {
        used: compact.format(used),
        total: compact.format(total),
        percent: ratio < 0.01 ? '<1' : String(Math.round(ratio * 100)),
      })
    : t('chat.tokenRingEmpty');
  const radius = 9;
  const length = 2 * Math.PI * radius;
  const level = ratio >= 0.9 ? 'high' : ratio >= 0.7 ? 'mid' : 'low';
  return (
    <span className={`cx-ring cx-ring-${level}`} role="img" aria-label={label} title={label}>
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <circle className="cx-ring-track" cx="12" cy="12" r={radius} />
        <circle
          className="cx-ring-fill"
          cx="12"
          cy="12"
          r={radius}
          strokeDasharray={`${(known ? Math.max(ratio, 0.02) : 0) * length} ${length}`}
        />
      </svg>
    </span>
  );
}
