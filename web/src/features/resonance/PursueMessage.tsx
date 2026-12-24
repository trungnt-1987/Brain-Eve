// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Theo đuổi tin này" under the owner's own message in an assistant's chat (bảng 2C B5, as
// ma_nguon-mau's goal requests): the assistant sets one goal from the message. The page holds
// which messages are already pursued; this draws the button and the result line.
import { Target } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { Goal } from './api';
import './i18n';
import './resonance.css';

function errText(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

export interface PursueMessageProps {
  /** The goal already formed from this message, if any. */
  goalId?: number;
  onPursue: () => Promise<Goal>;
}

/** Making a goal of one message: the words for the button now, and what came of it. */
export function usePursue(pursue: PursueMessageProps | undefined) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [made, setMade] = useState<Goal | null>(null);
  const [error, setError] = useState<string | null>(null);
  const done = made !== null || pursue?.goalId !== undefined;
  const label = busy ? t('resonance.pursue.working') : done ? t('resonance.pursue.already') : t('resonance.pursue.button');
  const run = () => {
    if (!pursue) return;
    setBusy(true);
    setError(null);
    pursue
      .onPursue()
      .then(setMade)
      .catch((err: unknown) => setError(errText(err)))
      .finally(() => setBusy(false));
  };
  return { busy, made, error, done, label, run };
}

export function PursueMessage({ compact, ...pursue }: PursueMessageProps & { compact?: boolean }) {
  const { t } = useTranslation();
  const { busy, made, error, done, label, run } = usePursue(pursue);

  if (compact) {
    // One icon among the hover icons beside the bubble; the result and an error float under it.
    return (
      <span className="rs-pursue-icon">
        <button
          type="button"
          title={done ? label : t('resonance.pursue.help')}
          aria-label={label}
          disabled={busy || done}
          onClick={run}
        >
          <Target aria-hidden="true" />
        </button>
        {made && (
          <p className="rs-pursue-note cx-saved" role="status">
            {t('resonance.pursue.done', { title: made.title })}
          </p>
        )}
        {error && (
          <p className="rs-pursue-note error" role="alert">
            {error}
          </p>
        )}
      </span>
    );
  }

  return (
    <div className="rs-pursue">
      <button
        type="button"
        className="cx-ghost pt-small"
        title={t('resonance.pursue.help')}
        disabled={busy || done}
        onClick={run}
      >
        <Target aria-hidden="true" />
        <span>{label}</span>
      </button>
      {made && (
        <p className="cx-saved" role="status">
          {t('resonance.pursue.done', { title: made.title })}
        </p>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
