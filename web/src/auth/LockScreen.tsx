// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Shown instead of the whole app while the session is locked (M9 PR2). The app's screens are
// unmounted, so nothing they loaded stays on the page, and the server refuses the session's
// requests until it opens again: with the 6-digit PIN, or with password and TOTP code.
import { Delete, KeyRound, LogOut } from 'lucide-react';
import { type FormEvent, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError, getSession, type SessionInfo, unlockWithPassword, unlockWithPin } from '../api';
import { shownName } from '../shell/UserAvatar';
import { inDesktop } from '../desktop/bridge';
import { AuthLayout } from './AuthLayout';

const PIN_LENGTH = 6;
const KEYS = ['1', '2', '3', '4', '5', '6', '7', '8', '9'];

interface Props {
  session: SessionInfo;
  onUnlocked: (session: SessionInfo) => void;
  /** The session is gone (too many wrong PINs, or it expired). */
  onEnded: (notice: string) => void;
  onSignOut: () => void;
}

export function LockScreen({ session, onUnlocked, onEnded, onSignOut }: Props) {
  const { t } = useTranslation();
  // Eve for Windows: one person, one window; there is no other account to sign in with.
  const desktop = inDesktop();
  const [mode, setMode] = useState<'pin' | 'password'>(session.pin_unlock ? 'pin' : 'password');
  const [pin, setPin] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const pinRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    document.title = `${t('lock.title')} · ${t('app.name')}`;
  }, [t]);

  useEffect(() => {
    (mode === 'pin' ? pinRef : passwordRef).current?.focus();
  }, [mode]);

  function explain(err: unknown): void {
    if (!(err instanceof ApiError)) {
      setError(t('lock.error.generic'));
      return;
    }
    if (err.code === 'wrong_pin') {
      setError(t('lock.error.wrong_pin', { count: Number(err.details.remaining ?? 0) }));
    } else if (err.code === 'pin_unavailable') {
      setMode('password');
      setError(t('lock.error.pin_unavailable'));
    } else if (err.status === 401 && mode === 'pin') {
      onEnded(t('lock.error.ended'));
    } else if (err.code === 'unauthenticated' || err.code === 'account_locked' || err.code === 'rate_limited') {
      if (err.code === 'unauthenticated') {
        // Wrong password or code, or the session itself has ended: ask which.
        getSession()
          .then((info) => {
            if (!info) onEnded(t('login.ended'));
          })
          .catch(() => undefined);
      }
      const minutes = Math.max(1, Math.ceil((err.retryAfter ?? 60) / 60));
      setError(t(`login.error.${err.code}`, { minutes }));
    } else {
      setError(t('lock.error.generic'));
    }
  }

  async function submitPin(value: string) {
    if (busy || value.length !== PIN_LENGTH) return;
    setBusy(true);
    setError(null);
    try {
      onUnlocked(await unlockWithPin(value));
    } catch (err) {
      setPin('');
      explain(err);
    } finally {
      setBusy(false);
    }
  }

  function changePin(value: string) {
    const digits = value.replace(/\D/g, '').slice(0, PIN_LENGTH);
    setPin(digits);
    if (digits.length === PIN_LENGTH) void submitPin(digits);
  }

  async function submitPassword(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onUnlocked(await unlockWithPassword(password));
    } catch (err) {
      setPassword('');
      explain(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout greeting={t('lock.hello', { name: shownName(session) })}>
      <h1>{t(desktop ? 'desktop.lockedHello' : 'lock.title')}</h1>
      <p className="auth-lead">
        {desktop ? t(mode === 'pin' ? 'desktop.lockedLead' : 'desktop.lockedPassword') : t(mode === 'pin' ? 'lock.leadPin' : 'lock.leadPassword')}
      </p>
      {mode === 'pin' ? (
        <form
          className="pin-form"
          onSubmit={(event) => {
            event.preventDefault();
            void submitPin(pin);
          }}
        >
          <label className="pin-label">
            <span>{t('lock.pin')}</span>
            <input
              ref={pinRef}
              className="pin-input"
              type="password"
              inputMode="numeric"
              autoComplete="off"
              maxLength={PIN_LENGTH}
              value={pin}
              // Not disabled: that takes the cursor out of the box, and a PIN typed again after a
              // wrong one would go nowhere (RQA1-05).
              readOnly={busy}
              onChange={(e) => changePin(e.target.value)}
              aria-describedby={error ? 'lock-error' : undefined}
            />
          </label>
          <div className="pin-dots" aria-hidden="true">
            {Array.from({ length: PIN_LENGTH }, (_, i) => (
              <span key={i} className={i < pin.length ? 'on' : undefined} />
            ))}
          </div>
          <div className="pin-pad">
            {KEYS.map((key) => (
              <button key={key} type="button" className="pin-key" disabled={busy} onClick={() => changePin(pin + key)}>
                {key}
              </button>
            ))}
            <span />
            <button type="button" className="pin-key" disabled={busy} onClick={() => changePin(`${pin}0`)}>
              0
            </button>
            <button
              type="button"
              className="pin-key pin-del"
              disabled={busy || pin.length === 0}
              aria-label={t('lock.delete')}
              onClick={() => setPin((v) => v.slice(0, -1))}
            >
              <Delete aria-hidden="true" />
            </button>
          </div>
        </form>
      ) : (
        <form onSubmit={submitPassword} noValidate>
          <label>
            {t('login.password')}
            <input
              ref={passwordRef}
              name="password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </label>
          <button type="submit" disabled={busy || !password}>
            {busy ? t('lock.unlocking') : t('lock.unlock')}
          </button>
          {!session.pin_set && <p className="muted">{t('lock.noPin')}</p>}
        </form>
      )}
      {error && (
        <p role="alert" id="lock-error" className="error">
          {error}
        </p>
      )}
      <div className="auth-actions">
        {session.pin_unlock && (
          <button
            type="button"
            className="btn-link"
            onClick={() => {
              setError(null);
              setMode(mode === 'pin' ? 'password' : 'pin');
            }}
          >
            <KeyRound aria-hidden="true" />
            {mode === 'pin' ? t(desktop ? 'desktop.usePassword' : 'lock.usePassword') : t('lock.usePin')}
          </button>
        )}
        {!desktop && (
          <button type="button" className="btn-link" onClick={onSignOut}>
            <LogOut aria-hidden="true" />
            {t('home.logout')}
          </button>
        )}
      </div>
    </AuthLayout>
  );
}
