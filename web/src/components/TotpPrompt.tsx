// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Inline confirmation for actions that widen what Eve may do (round 6: raise a tool to full).
// The server checks the value; this only collects it. ``mode`` picks what is asked (M12, owner
// 03/12): a TOTP code (default), the password or PIN ("secret"), or nothing but the button
// ("none", for actions that only keep the confirm box, such as turning a plugin on).
// With two-factor sign-in off (optional since v0.0.3 Đợt 5, 5B) "totp" asks for the password
// or PIN instead, which the server then checks in its place.
import { type FormEvent, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';

import { NO_SECRET, useNoSecret, useTwoFactorOn } from '../auth/twoFactor';
import { useKept } from '../ui/useKept';
import './totp.css';

export type ConfirmMode = 'totp' | 'secret' | 'none';

export interface TotpPromptProps {
  mode?: ConfirmMode;
  title: ReactNode;
  /** One or two sentences on what the change allows. */
  help?: ReactNode;
  /** Extra fields, such as an "I understand" checkbox. */
  children?: ReactNode;
  confirmLabel: string;
  busy?: boolean;
  error?: string | null;
  /** Further condition for the confirm button besides the code. */
  ready?: boolean;
  /** Shown while ``ready`` is false, so a greyed-out button says what is missing. */
  notReadyHint?: string;
  onConfirm: (code: string) => void;
  onCancel: () => void;
}

export function TotpPrompt({
  mode: asked = 'totp',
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
  const twoFactor = useTwoFactorOn();
  const noSecret = useNoSecret();
  const mode: ConfirmMode = noSecret ? 'none' : asked === 'totp' && !twoFactor ? 'secret' : asked;
  const [code, setCode] = useKept(`totp:${title}`, '');

  const filled = mode === 'none' || (mode === 'secret' ? code.length > 0 : code.length === 6);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (filled && ready) onConfirm(noSecret && asked !== 'none' ? NO_SECRET : code);
  }

  return (
    <form className="totp-box" onSubmit={submit} aria-label={t(mode === 'totp' ? 'totp.title' : 'totp.confirmTitle')}>
      <p className="totp-title">
        <strong>{title}</strong>
      </p>
      {help && <p className="totp-help">{help}</p>}
      {children}
      {mode === 'totp' && (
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
      )}
      {mode === 'secret' && (
        <label className="totp-field">
          <span>{t('totp.secretLabel')}</span>
          <input
            autoFocus
            type="password"
            autoComplete="current-password"
            maxLength={256}
            required
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
        </label>
      )}
      {!ready && notReadyHint && <p className="totp-hint">{notReadyHint}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="totp-actions">
        <button type="button" className="secondary" onClick={onCancel}>
          {t('totp.cancel')}
        </button>
        <button type="submit" disabled={busy || !filled || !ready}>
          {confirmLabel}
        </button>
      </div>
    </form>
  );
}
