// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Quên mật khẩu?" on the sign-in page (v0.1.0, B10): a recovery code of the account sets a new
// password (two-factor sign-in on or off; the owner decides that). It does not sign anyone in:
// with two-factor on the next sign-in still asks for a code. With no recovery code left the page
// points to the command on the server.
import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError, recoverPassword } from '../api';
import '../features/settings/i18n';

const POLICY = ['length', 'repetitive', 'username', 'common'];

export function ForgotPassword({ onDone, onBack }: { onDone: () => void; onBack: () => void }) {
  const { t } = useTranslation();
  const [username, setUsername] = useState('');
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const [again, setAgain] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (password !== again) {
      setError(t('login.forgot.mismatch'));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await recoverPassword(username.trim(), code.trim(), password);
      onDone();
    } catch (err) {
      if (err instanceof ApiError && err.code === 'weak_password') {
        const reason = String(err.details.reason ?? '');
        setError(t(`settings.password.error.${POLICY.includes(reason) ? reason : 'length'}`));
      } else if (err instanceof ApiError && ['account_locked', 'rate_limited'].includes(err.code)) {
        const minutes = Math.max(1, Math.ceil((err.retryAfter ?? 60) / 60));
        setError(t(`login.error.${err.code}`, { minutes }));
      } else {
        setError(t('login.forgot.invalid'));
      }
      setCode('');
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h1>{t('login.forgot.title')}</h1>
      <p className="auth-lead">{t('login.forgot.lead')}</p>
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
          {t('login.forgot.code')}
          <input
            name="recovery"
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
            maxLength={40}
            value={code}
            onChange={(e) => setCode(e.target.value)}
            required
          />
        </label>
        <label>
          {t('login.forgot.newPassword')}
          <input
            name="new-password"
            type="password"
            autoComplete="new-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </label>
        <label>
          {t('login.forgot.again')}
          <input
            name="new-password-again"
            type="password"
            autoComplete="new-password"
            value={again}
            onChange={(e) => setAgain(e.target.value)}
            required
          />
        </label>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        <button type="submit" disabled={busy || !username.trim() || !code.trim() || !password || !again}>
          {busy ? t('login.forgot.submitting') : t('login.forgot.submit')}
        </button>
        <button type="button" className="btn-link" onClick={onBack}>
          {t('login.forgot.back')}
        </button>
      </form>
      <p className="auth-lead">{t('login.forgot.noCodes')}</p>
      <pre className="auth-command">{t('login.forgot.command')}</pre>
    </>
  );
}
