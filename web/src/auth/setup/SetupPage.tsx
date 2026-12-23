// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Thiết lập lần đầu" (v0.0.3 Đợt 1, D2): while Eve has no owner, the sign-in page shows this
// instead. 1) setup code + sign-in name, 2) password and, only if ticked, the authenticator
// app (QR code and key) checked with one 6-digit code (optional since v0.0.3 Đợt 5, 5B),
// 3) done (with the recovery codes when two-factor was turned on), go and sign in. The setup code comes from the
// installer or `eve owner setup-code` on the server; whoever ran it never sees the password or
// the TOTP key. Nothing is created before step 2 succeeds.
import { Check, Copy } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { TFunction } from 'i18next';

import { ApiError } from '../../api';
import { RecoveryCodes } from '../../components/RecoveryCodes';
import { AuthLayout } from '../AuthLayout';
import { beginSetup, finishSetup, type SetupBegin, type SetupRestoreSource } from './setupApi';
import { SetupRestore } from './SetupRestore';
import './i18n';
import './setup.css';

const POLICY = ['length', 'repetitive', 'username', 'common'];
const KNOWN = ['wrong_setup_code', 'account_locked', 'invalid_username', 'wrong_code', 'conflict', 'rate_limited'];
export const SETUP_COMMAND = 'docker compose run --rm eve-server eve owner setup-code';

function errorText(err: unknown, t: TFunction): string {
  if (!(err instanceof ApiError)) return t('setup.error.generic');
  if (err.code === 'weak_password') {
    const reason = String(err.details.reason ?? '');
    return t(`setup.error.${POLICY.includes(reason) ? reason : 'length'}`);
  }
  const minutes = Math.max(1, Math.ceil((err.retryAfter ?? 60) / 60));
  return t(`setup.error.${KNOWN.includes(err.code) ? err.code : 'generic'}`, { minutes });
}

/** Group the base32 key in fours so it can be typed into an app. */
function grouped(secret: string): string {
  return secret.replace(/(.{4})(?=.)/g, '$1 ');
}

export function SetupNoCode({ onReload }: { onReload: () => void }) {
  const { t } = useTranslation();
  return (
    <AuthLayout greeting={t('setup.greeting')}>
      <h1>{t('setup.noCode.title')}</h1>
      <p className="auth-lead">{t('setup.noCode.body')}</p>
      <pre className="setup-cmd">
        <code>{SETUP_COMMAND}</code>
      </pre>
      <button type="button" onClick={onReload}>
        {t('setup.noCode.reload')}
      </button>
    </AuthLayout>
  );
}

export function SetupPage({ onDone, clouds }: { onDone: () => void; clouds?: SetupRestoreSource[] }) {
  const { t } = useTranslation();
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [code, setCode] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [password2, setPassword2] = useState('');
  const [totp, setTotp] = useState('');
  const [withTotp, setWithTotp] = useState(false);
  const [codes, setCodes] = useState<string[]>([]);
  const [begun, setBegun] = useState<SetupBegin | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [restoring, setRestoring] = useState(false);
  const name = username.trim().toLowerCase();

  async function next(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setBegun(await beginSetup(code.trim(), name));
      setStep(2);
    } catch (err) {
      setError(errorText(err, t));
    } finally {
      setBusy(false);
    }
  }

  async function create(event: FormEvent) {
    event.preventDefault();
    if (!begun) return;
    if (password !== password2) {
      setError(t('setup.error.mismatch'));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const done = await finishSetup(
        withTotp
          ? { code: code.trim(), username: name, password, secret: begun.secret, totp }
          : { code: code.trim(), username: name, password },
      );
      setCodes(done.recovery_codes);
      setPassword('');
      setPassword2('');
      setStep(3);
    } catch (err) {
      setError(errorText(err, t));
      setTotp('');
      if (err instanceof ApiError && err.code === 'wrong_setup_code') {
        // The code ended (expired or used up): start again from step 1.
        setBegun(null);
        setStep(1);
      }
    } finally {
      setBusy(false);
    }
  }

  async function copy() {
    if (!begun) return;
    try {
      await navigator.clipboard.writeText(begun.secret);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      // No clipboard (http on a LAN address): the key is on screen to type or select.
    }
  }

  if (restoring) {
    return <SetupRestore clouds={clouds} onBack={() => setRestoring(false)} onDone={onDone} />;
  }

  if (step === 3) {
    return (
      <AuthLayout greeting={t('setup.greeting')}>
        <h1>{t('setup.doneTitle')}</h1>
        <p className="auth-lead" role="status">
          {t(codes.length ? 'setup.doneBody' : 'setup.doneBodyNoCode', { username: name })}
        </p>
        {codes.length > 0 ? (
          <RecoveryCodes codes={codes} onDone={onDone} />
        ) : (
          <button type="button" onClick={onDone}>
            {t('setup.toLogin')}
          </button>
        )}
      </AuthLayout>
    );
  }

  return (
    <AuthLayout greeting={t('setup.greeting')}>
      <div className="setup-head">
        <h1>{t('setup.title')}</h1>
        <span className="setup-step">{t('setup.step', { n: step })}</span>
      </div>
      {step === 1 ? (
        <>
          <p className="auth-lead">{t('setup.lead')}</p>
          <form onSubmit={next} noValidate>
            <label>
              {t('setup.code')}
              <input
                name="setup-code"
                autoComplete="off"
                autoCapitalize="characters"
                spellCheck={false}
                value={code}
                onChange={(e) => setCode(e.target.value.toUpperCase())}
                aria-describedby="setup-code-hint"
                required
              />
              <span className="setup-hint" id="setup-code-hint">
                {t('setup.codeHint')}
              </span>
            </label>
            <label>
              {t('setup.username')}
              <input
                name="username"
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                aria-describedby="setup-user-hint"
                required
              />
              <span className="setup-hint" id="setup-user-hint">
                {t('setup.usernameHint')}
              </span>
            </label>
            {error && (
              <p role="alert" className="error">
                {error}
              </p>
            )}
            <button type="submit" disabled={busy || code.trim().length < 20 || name.length < 3}>
              {busy ? t('setup.checking') : t('setup.next')}
            </button>
          </form>
          <div className="setup-restore-link">
            <button type="button" className="btn-link" onClick={() => setRestoring(true)}>
              {t('setup.restore.link')}
            </button>
            <span className="setup-hint">{t('setup.restore.linkHint')}</span>
          </div>
        </>
      ) : (
        <form onSubmit={create} noValidate>
          <label>
            {t('setup.password')}
            <input
              name="new-password"
              type="password"
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              aria-describedby="setup-pass-hint"
              required
            />
            <span className="setup-hint" id="setup-pass-hint">
              {t('setup.passwordHint')}
            </span>
          </label>
          <label>
            {t('setup.password2')}
            <input
              name="new-password-2"
              type="password"
              autoComplete="new-password"
              value={password2}
              onChange={(e) => setPassword2(e.target.value)}
              required
            />
          </label>
          <label className="setup-check">
            <input type="checkbox" checked={withTotp} onChange={(e) => setWithTotp(e.target.checked)} />
            {t('setup.withTotp')}
          </label>
          <span className="setup-hint">{t('setup.withTotpHint')}</span>
          {withTotp && begun && (
            <section className="setup-qr" aria-labelledby="setup-qr-title">
              <h2 id="setup-qr-title">{t('setup.qrTitle')}</h2>
              <p className="setup-hint">{t('setup.qrLead')}</p>
              <img src={begun.qr} alt={t('setup.qrAlt')} width={200} height={200} />
              <div className="setup-secret">
                <span className="setup-hint">{t('setup.secret')}</span>
                <code>{grouped(begun.secret)}</code>
                <button type="button" className="btn-link" onClick={() => void copy()}>
                  {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
                  {copied ? t('setup.copied') : t('setup.copy')}
                </button>
              </div>
            </section>
          )}
          {withTotp && (
            <label>
              {t('setup.totp')}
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
          )}
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          <button type="submit" disabled={busy || !password || !password2 || (withTotp && totp.length !== 6)}>
            {busy ? t('setup.creating') : t('setup.create')}
          </button>
          <div className="auth-actions">
            <button
              type="button"
              className="btn-link"
              onClick={() => {
                setStep(1);
                setBegun(null);
                setError(null);
                setTotp('');
              }}
            >
              {t('setup.back')}
            </button>
          </div>
        </form>
      )}
    </AuthLayout>
  );
}
