// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The box that confirms a sensitive step: the 6-digit code from the authenticator app when
// two-factor sign-in is on, else the password or PIN (v0.0.3 Đợt 5, 5B). The server checks
// whichever comes, so this only picks the label and the keyboard.
import { type Ref, useEffect } from 'react';
import { useTranslation } from 'react-i18next';

import { NO_SECRET, useNoSecret, useTwoFactorOn } from '../auth/twoFactor';

interface Props {
  value: string;
  onChange: (value: string) => void;
  /** Label for the 6-digit code; the password label is shared. */
  codeLabel: string;
  className?: string;
  autoFocus?: boolean;
  inputRef?: Ref<HTMLInputElement>;
  describedBy?: string;
}

/** The value is complete enough to send. */
export function stepUpReady(value: string, twoFactor: boolean): boolean {
  return twoFactor ? value.length === 6 : value.length > 0;
}

export function StepUpField({ value, onChange, codeLabel, className, autoFocus, inputRef, describedBy }: Props) {
  const { t } = useTranslation();
  const twoFactor = useTwoFactorOn();
  const noSecret = useNoSecret();
  useEffect(() => {
    if (noSecret && !value) onChange(NO_SECRET);
  }, [noSecret, value, onChange]);
  if (noSecret) return null;
  return (
    <label className={className}>
      <span>{twoFactor ? codeLabel : t('totp.secretLabel')}</span>
      {twoFactor ? (
        <input
          autoFocus={autoFocus}
          ref={inputRef}
          aria-describedby={describedBy}
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={6}
          value={value}
          onChange={(e) => onChange(e.target.value.replace(/\D/g, '').slice(0, 6))}
        />
      ) : (
        <input
          autoFocus={autoFocus}
          ref={inputRef}
          aria-describedby={describedBy}
          type="password"
          autoComplete="current-password"
          maxLength={256}
          value={value}
          onChange={(e) => onChange(e.target.value)}
        />
      )}
    </label>
  );
}
