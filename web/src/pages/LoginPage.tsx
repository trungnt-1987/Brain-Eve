// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Sign-in with username, password and TOTP code, on the branded page (M9 PR2).
import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError, login, type SessionInfo } from '../api';
import { AuthLayout } from '../auth/AuthLayout';

interface Props {
  onSignedIn: (session: SessionInfo) => void;
  /** Why the owner is back here, e.g. the session ended after too many wrong PINs. */
  notice?: string | null;
}

export function LoginPage({ onSignedIn, notice }: Props) {
  const { t } = useTranslation();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [totp, setTotp] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onSignedIn(await login(username, password, totp));
    } catch (err) {
      if (err instanceof ApiError) {
        const known = ['unauthenticated', 'account_locked', 'rate_limited', 'csrf_origin'];
        const key = known.includes(err.code) ? err.code : 'generic';
        const minutes = Math.max(1, Math.ceil((err.retryAfter ?? 60) / 60));
        setError(t(`login.error.${key}`, { minutes }));
      } else {
        setError(t('login.error.generic'));
      }
      setPassword('');
      setTotp('');
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout greeting={t('login.greeting')}>
      <h1>{t('login.title')}</h1>
      <p className="auth-lead">{t('login.lead')}</p>
      {notice && !error && (
        <p className="auth-notice" role="status">
          {notice}
        </p>
      )}
      <form onSubmit={submit} noValidate>
        <label>
          {t('login.username')}
          <input
            name="username"
            autoComplete="username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            required
          />
        </label>
        <label>
          {t('login.password')}
          <input
            name="password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </label>
        <label>
          {t('login.totp')}
          <input
            name="totp"
            inputMode="numeric"
            autoComplete="one-time-code"
            pattern="[0-9]{6}"
            maxLength={6}
            value={totp}
            onChange={(e) => setTotp(e.target.value.replace(/\D/g, ''))}
            required
          />
        </label>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        <button type="submit" disabled={busy || !username || !password || totp.length !== 6}>
          {busy ? t('login.submitting') : t('login.submit')}
        </button>
      </form>
    </AuthLayout>
  );
}
