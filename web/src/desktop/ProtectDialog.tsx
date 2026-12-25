// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The first PIN of Eve for Windows, together with the Eve password that helps when the PIN is
// forgotten. Until then Windows' own sign-in is the only lock.
import { type FormEvent, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { KeyRound, X } from 'lucide-react';

import { ApiError, getSession, type SessionInfo } from '../api';
import { useDialogKeys } from '../features/learning/dialog';
import { protect } from './bridge';
import './desktop.css';
import './i18n';

const digits = (value: string) => value.replace(/\D/g, '').slice(0, 6);

interface Props {
  username: string;
  onClose: () => void;
  onDone: (session: SessionInfo) => void;
}

export function ProtectDialog({ username, onClose, onDone }: Props) {
  const { t } = useTranslation();
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const first = useRef<HTMLInputElement>(null);
  const [pin, setPin] = useState('');
  const [pinAgain, setPinAgain] = useState('');
  const [password, setPassword] = useState('');
  const [passwordAgain, setPasswordAgain] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useDialogKeys(box, first, () => {
    if (!busy) onClose();
  });

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (pin !== pinAgain) return setError(t('desktop.protect.pinDiffers'));
    if (password !== passwordAgain) return setError(t('desktop.protect.passwordDiffers'));
    setBusy(true);
    setError(null);
    try {
      await protect(pin, password);
      const session = await getSession();
      if (session) onDone(session);
      return;
    } catch (err) {
      const code = err instanceof ApiError ? err.code : '';
      setError(
        t(code === 'weak_pin' ? 'desktop.protect.weakPin' : code === 'weak_password' ? 'desktop.protect.weakPassword' : 'desktop.error'),
      );
    }
    setBusy(false);
  }

  const ready = pin.length === 6 && pinAgain.length === 6 && password.length >= 12 && passwordAgain.length > 0;
  const pinField = (label: string, value: string, set: (value: string) => void, ref?: typeof first) => (
    <label>
      {label}
      <input ref={ref} type="password" inputMode="numeric" autoComplete="off" maxLength={6} value={value} onChange={(e) => set(digits(e.target.value))} />
    </label>
  );
  const passwordField = (label: string, value: string, set: (value: string) => void) => (
    <label>
      {label}
      <input type="password" autoComplete="new-password" maxLength={256} value={value} onChange={(e) => set(e.target.value)} />
    </label>
  );

  return createPortal(
    <div className="key-scrim">
      <div className="key-dialog dk-dialog" role="dialog" aria-modal="true" aria-labelledby={`${id}-t`} ref={box} tabIndex={-1}>
        <div className="key-dialog-head">
          <h2 id={`${id}-t`}>
            <KeyRound aria-hidden="true" />
            {t('desktop.protect.title')}
          </h2>
          <button type="button" className="icon-btn" onClick={onClose} disabled={busy} aria-label={t('desktop.cancel')}>
            <X aria-hidden="true" />
          </button>
        </div>
        <div className="key-dialog-body">
          <p className="muted">{t('desktop.protect.lead')}</p>
          <form className="acct-form dk-form" onSubmit={(e) => void submit(e)} noValidate>
            <input type="text" name="username" autoComplete="username" value={username} readOnly hidden />
            <div className="dk-pair">
              {pinField(t('desktop.protect.pin'), pin, setPin, first)}
              {pinField(t('desktop.protect.pinAgain'), pinAgain, setPinAgain)}
            </div>
            {passwordField(t('desktop.protect.password'), password, setPassword)}
            {passwordField(t('desktop.protect.passwordAgain'), passwordAgain, setPasswordAgain)}
            {error && (
              <p role="alert" className="error">
                {error}
              </p>
            )}
            <div className="dk-actions">
              <button type="button" className="secondary" disabled={busy} onClick={onClose}>
                {t('desktop.cancel')}
              </button>
              <button type="submit" disabled={busy || !ready}>
                {t('desktop.protect.save')}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>,
    document.body,
  );
}
