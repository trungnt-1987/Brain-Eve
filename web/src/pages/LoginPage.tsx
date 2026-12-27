// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Sign-in with username and password, on the branded page (M9 PR2). The code from the
// authenticator app is asked only when the account has two-factor sign-in on: the server answers
// ``totp_required`` to a right password, then the code box shows (v0.0.3 Đợt 5, 5B). A
// recovery code works in the same box.
import { MicOff } from 'lucide-react';
import { type FormEvent, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError, login, type SessionInfo } from '../api';
import { AuthLayout } from '../auth/AuthLayout';
import { useRecording } from '../recording';
import { ForgotPassword } from './ForgotPassword';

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
  const [needCode, setNeedCode] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [forgot, setForgot] = useState(false);
  const [reset, setReset] = useState(false);
  const recording = useRecording();
  const codeBox = useRef<HTMLInputElement>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    // The button stays on; a missing piece is named next to the form and the field gets the focus
    // (Cổng 3, UI-022), instead of a faded button that does not say what is missing.
    const missing = !username ? 'username' : !password ? 'password' : needCode && totp.trim().length < 6 ? 'totp' : null;
    if (missing) {
      setError(t(`login.error.missing_${missing}`));
      (event.currentTarget.elements.namedItem(missing) as HTMLInputElement | null)?.focus();
      return;
    }
    setBusy(true);
    setError(null);
    try {
      onSignedIn(await login(username, password, needCode ? totp : ''));
    } catch (err) {
      if (err instanceof ApiError && err.code === 'totp_required') {
        setNeedCode(true);
        setTotp('');
        return;
      }
      if (err instanceof ApiError) {
        const known = ['unauthenticated', 'account_locked', 'rate_limited', 'csrf_origin'];
        const key = known.includes(err.code) ? err.code : 'generic';
        const minutes = Math.max(1, Math.ceil((err.retryAfter ?? 60) / 60));
        setError(t(`login.error.${key}`, { minutes }));
      } else {
        setError(t('login.error.generic'));
      }
      setTotp('');
      // A mistyped code: the password was right, only the code is asked again (QA1-02). A locked
      // account starts over.
      if (needCode && !(err instanceof ApiError && err.code === 'account_locked')) {
        codeBox.current?.focus();
        return;
      }
      setPassword('');
      setNeedCode(false);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout greeting={t('login.greeting')}>
      {recording && (
        <div className="auth-notice auth-recording">
          <span role="status">{t('login.recording')}</span>
          <button type="button" className="secondary" onClick={recording.stop}>
            <MicOff aria-hidden="true" />
            {t('login.stopRecording')}
          </button>
        </div>
      )}
      {forgot ? (
        <ForgotPassword
          onBack={() => setForgot(false)}
          onDone={() => {
            setForgot(false);
            setReset(true);
            setPassword('');
            setError(null);
          }}
        />
      ) : (
        <>
      <h1>{t('login.title')}</h1>
      <p className="auth-lead">{t('login.lead')}</p>
      {reset && !error && (
        <p className="auth-notice" role="status">
          {t('login.forgot.done')}
        </p>
      )}
      {notice && !error && !reset && (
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
        {needCode && (
          <>
            <p className="auth-notice" role="status">
              {t('login.asked2fa')}
            </p>
            <label>
              {t('login.code2fa')}
              <input
                ref={codeBox}
                name="totp"
                autoFocus
                autoComplete="one-time-code"
                autoCapitalize="characters"
                spellCheck={false}
                maxLength={20}
                value={totp}
                onChange={(e) => setTotp(e.target.value)}
                required
              />
            </label>
            <button
              type="button"
              className="btn-link"
              onClick={() => {
                setNeedCode(false);
                setTotp('');
              }}
            >
              {t('login.back2fa')}
            </button>
          </>
        )}
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        <button type="submit" disabled={busy}>
          {busy ? t('login.submitting') : t('login.submit')}
        </button>
        <button type="button" className="btn-link" onClick={() => setForgot(true)}>
          {t('login.forgot.link')}
        </button>
      </form>
        </>
      )}
    </AuthLayout>
  );
}
