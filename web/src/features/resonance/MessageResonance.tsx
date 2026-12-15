// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Under an assistant's answer in its own chat (v0.0.3 Q4): the six emoji that set its rhythm,
// "Đáng lẽ nên nói" / "Nên im" on a message it sent by itself, and "Tin này thế nào?" under a
// goal report. The page holds the state; this only draws it and calls back.
import { ThumbsUp } from 'lucide-react';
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

/** ``extras`` leaves out the emoji row (a chat that draws the corner thumbs-up instead). */

const REASONS: Reason[] = ['too_long', 'too_many', 'unclear'];

/**
 * The thumbs-up at the bottom-right corner of an answer (v0.1.4, as in Zalo): it shows on hover,
 * a pill with the six emoji opens above it, and the chosen emoji stays as a small chip. It takes
 * no room in the chat: the corner overlaps the bubble's edge.
 */
export function ReactCorner({ choices, reaction, onReact }: Pick<MessageResonanceProps, 'choices' | 'reaction' | 'onReact'>) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const current = reaction?.emoji ?? null;
  return (
    <div
      className={`rs-corner${current ? ' has-emoji' : ''}${open ? ' is-open' : ''}`}
      onMouseLeave={() => setOpen(false)}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false);
      }}
    >
      <div className="rs-pill" role="group" aria-label={t('resonance.msg.react')}>
        {choices.map((e) => {
          const on = current === e;
          const label = t(on ? 'resonance.msg.takeBack' : 'resonance.msg.reactWith', { emoji: e });
          return (
            <button
              key={e}
              type="button"
              aria-pressed={on}
              aria-label={label}
              title={label}
              onClick={() => {
                onReact(on ? null : e);
                setOpen(false);
              }}
            >
              {e}
            </button>
          );
        })}
      </div>
      <button
        type="button"
        className="rs-like"
        aria-haspopup="true"
        aria-expanded={open}
        aria-label={t('resonance.msg.react')}
        title={t('resonance.msg.react')}
        onMouseEnter={() => setOpen(true)}
        onClick={() => setOpen((v) => !v)}
      >
        {current ? <span aria-hidden="true">{current}</span> : <ThumbsUp aria-hidden="true" />}
      </button>
    </div>
  );
}

export function MessageResonance({
  choices,
  reaction,
  report,
  feedback,
  onReact,
  onFeedback,
  extras,
}: MessageResonanceProps & { extras?: boolean }) {
  const { t } = useTranslation();
  const [asking, setAsking] = useState(false);
  const current = reaction?.emoji ?? null;
  const verdict = feedback?.verdict ?? null;

  return (
    <div className="rs-msg">
      {!extras && (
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
      )}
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
