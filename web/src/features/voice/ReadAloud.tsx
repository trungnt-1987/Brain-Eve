// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Đọc to" under an answer (v0.0.3 Đợt 5, 5E): reads it with the voice of Cài đặt > Giọng nói;
// pressed again, it stops.
import { Square, Volume2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { onSpeaking, speak, speakingNow } from './speaker';
import './i18n';
import './voice.css';

const REASONS = new Set(['key', 'limit', 'refused', 'missing', 'browser']);

export function readError(error: unknown, t: ReturnType<typeof useTranslation>['t']): string {
  let reason = 'other';
  if (error instanceof ApiError) {
    const given = String(error.details?.reason ?? '');
    if (REASONS.has(given)) reason = given;
  } else if (error instanceof Error && error.message === 'no_browser_voice') reason = 'browser';
  return t('voice.read.error', { reason: t(`voice.read.reasons.${reason}`) });
}

/** Whether the text ``id`` is being read out, and the way to start or stop it. */
export function useReadAloud(id: string, text: string) {
  const { t } = useTranslation();
  const [speaking, setSpeaking] = useState(speakingNow() === id);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => onSpeaking((now) => setSpeaking(now === id)), [id]);
  const toggle = () => {
    setError(null);
    speak(id, text).catch((e: unknown) => setError(readError(e, t)));
  };
  return { speaking, error, toggle };
}

export function ReadAloud({ id, text }: { id: string; text: string }) {
  const { t } = useTranslation();
  const { speaking, error, toggle } = useReadAloud(id, text);
  return (
    <>
      <button
        type="button"
        aria-pressed={speaking}
        onClick={toggle}
      >
        {speaking ? <Square aria-hidden="true" /> : <Volume2 aria-hidden="true" />}
        <span>{speaking ? t('voice.read.stop') : t('voice.read.start')}</span>
      </button>
      {error && (
        <span className="cx-read-error" role="alert">
          {error}
        </span>
      )}
    </>
  );
}
