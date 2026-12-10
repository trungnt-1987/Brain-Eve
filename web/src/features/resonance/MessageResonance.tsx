// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Under an assistant's answer in its own chat (v0.0.3 Q4): the six emoji that set its rhythm,
// "Đáng lẽ nên nói" / "Nên im" on a message it sent by itself, and "Tin này thế nào?" under a
// goal report. The page holds the state; this only draws it and calls back.
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { Feedback, Reaction, Reason, Verdict } from './api';
import './i18n';
import './resonance.css';

export interface MessageResonanceProps {
  choices: string[];
  reaction?: Reaction;
  /** A goal report that takes feedback ("succeeded" or "update"). */
  report?: boolean;
  feedback?: Feedback;
  onReact: (emoji: string | null, speak?: 'speak' | 'silent' | null) => void;
  onFeedback: (verdict: Verdict | null, reason?: Reason | null) => void;
}

const REASONS: Reason[] = ['too_long', 'too_many', 'unclear'];

export function MessageResonance({ choices, reaction, report, feedback, onReact, onFeedback }: MessageResonanceProps) {
  const { t } = useTranslation();
  const [asking, setAsking] = useState(false);
  const current = reaction?.emoji ?? null;
  const verdict = feedback?.verdict ?? null;

  return (
    <div className="rs-msg">
      <div className="rs-emoji" role="group" aria-label={t('resonance.msg.react')}>
        {choices.map((e) => {
          const on = current === e;
          return (
            <button
              key={e}
              type="button"
              aria-pressed={on}
              aria-label={t(on ? 'resonance.msg.takeBack' : 'resonance.msg.reactWith', { emoji: e })}
              title={t(on ? 'resonance.msg.takeBack' : 'resonance.msg.reactWith', { emoji: e })}
              onClick={() => onReact(on ? null : e)}
            >
              {e}
            </button>
          );
        })}
      </div>
      {reaction?.auto && (
        <div className="rs-speak" role="group" aria-label={t('resonance.msg.autoNote')}>
          <small className="muted">{t('resonance.msg.autoNote')}</small>
          {(['speak', 'silent'] as const).map((s) => (
            <button
              key={s}
              type="button"
              className="cx-ghost pt-small"
              aria-pressed={reaction.speak === s}
              onClick={() => onReact(current, s)}
            >
              {t(`resonance.msg.${s}`)}
            </button>
          ))}
        </div>
      )}
      {report && (
        <div className="rs-speak" role="group" aria-label={t('resonance.msg.howWas')}>
          <small className="muted">{t('resonance.msg.howWas')}</small>
          <button
            type="button"
            className="cx-ghost pt-small"
            aria-pressed={verdict === 'useful'}
            onClick={() => {
              setAsking(false);
              onFeedback(verdict === 'useful' ? null : 'useful');
            }}
          >
            {t('resonance.msg.useful')}
          </button>
          <button
            type="button"
            className="cx-ghost pt-small"
            aria-pressed={verdict === 'not_ok'}
            aria-expanded={asking}
            onClick={() => {
              if (verdict === 'not_ok') {
                setAsking(false);
                onFeedback(null);
              } else setAsking(!asking);
            }}
          >
            {t('resonance.msg.notOk')}
            {verdict === 'not_ok' && feedback?.reason ? `: ${t(`resonance.msg.reasons.${feedback.reason}`)}` : ''}
          </button>
          {asking &&
            REASONS.map((r) => (
              <button
                key={r}
                type="button"
                className="cx-ghost pt-small"
                onClick={() => {
                  setAsking(false);
                  onFeedback('not_ok', r);
                }}
              >
                {t(`resonance.msg.reasons.${r}`)}
              </button>
            ))}
        </div>
      )}
    </div>
  );
}
