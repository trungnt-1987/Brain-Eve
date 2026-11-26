// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Inline TOTP confirmation for actions that widen what Eve may do (round 6: raise a tool to
// full, turn a plugin on). The server checks the code; this only collects it.
import { type FormEvent, type ReactNode, useState } from 'react';
import { useTranslation } from 'react-i18next';

import './totp.css';

export interface TotpPromptProps {
  title: ReactNode;
  /** One or two sentences on what the change allows. */
  help?: ReactNode;
  /** Extra fields, such as an "I understand" checkbox. */
  children?: ReactNode;
  confirmLabel: string;
  busy?: boolean;
  error?: string | null;
  /** Further condition for the confirm button besides a 6-digit code. */
  ready?: boolean;
  /** Shown while ``ready`` is false, so a greyed-out button says what is missing. */
  notReadyHint?: string;
  onConfirm: (code: string) => void;
  onCancel: () => void;
}

export function TotpPrompt({
  title,
  help,
  children,
  confirmLabel,
  busy = false,
  error,
  ready = true,
  notReadyHint,
  onConfirm,
  onCancel,
}: TotpPromptProps) {
  const { t } = useTranslation();
  const [code, setCode] = useState('');

  function submit(event: FormEvent) {
    event.preventDefault();
    if (code.length === 6 && ready) onConfirm(code);
  }

  return (
    <form className="totp-box" onSubmit={submit} aria-label={t('totp.title')}>
      <p className="totp-title">
        <strong>{title}</strong>
      </p>
      {help && <p className="totp-help">{help}</p>}
      {children}
      <label className="totp-field">
        <span>{t('totp.label')}</span>
        <input
          autoFocus
          inputMode="numeric"
          autoComplete="one-time-code"
          pattern="[0-9]{6}"
          maxLength={6}
          required
          value={code}
          onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))}
        />
      </label>
      {!ready && notReadyHint && <p className="totp-hint">{notReadyHint}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="totp-actions">
        <button type="button" className="btn-soft" onClick={onCancel}>
          {t('totp.cancel')}
        </button>
        <button type="submit" className="btn-primary" disabled={busy || code.length !== 6 || !ready}>
          {confirmLabel}
        </button>
      </div>
    </form>
  );
}
