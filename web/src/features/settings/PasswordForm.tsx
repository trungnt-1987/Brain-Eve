// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Đổi mật khẩu" (round 12 S3): current password and a fresh two-factor code; the new one at
// least 12 characters, with a strength bar, and the server refuses common passwords. Every
// other device is signed out; other tabs of this browser pick up the new CSRF token.
import { KeyRound } from 'lucide-react';
import { type FormEvent, useId, useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { TFunction } from 'i18next';

import { ApiError } from '../../api';
import { postSession } from '../../auth/sessionChannel';
import { changePassword } from './settingsApi';
import { strength } from './strength';
import './i18n';

const POLICY = ['length', 'repetitive', 'username', 'common', 'same'];

function errorText(err: unknown, t: TFunction): string {
  if (!(err instanceof ApiError)) return t('settings.password.error.generic');
  const minutes = Math.max(1, Math.ceil((err.retryAfter ?? 60) / 60));
  if (err.code === 'weak_password') {
    const reason = String(err.details.reason ?? '');
    return t(`settings.password.error.${POLICY.includes(reason) ? reason : 'length'}`);
  }
  if (['wrong_password', 'account_locked', 'rate_limited'].includes(err.code)) {
    return t(`settings.password.error.${err.code}`, { minutes });
  }
  return t('settings.password.error.generic');
}

export function PasswordForm({ username }: { username: string }) {
  const { t } = useTranslation();
  const id = useId();
  const [open, setOpen] = useState(false);
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [again, setAgain] = useState('');
  const [totp, setTotp] = useState('');
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);

  function reset(nextOpen: boolean) {
    setOpen(nextOpen);
    setCurrent('');
    setNext('');
    setAgain('');
    setTotp('');
    setShow(false);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (next !== again) {
      setStatus({ ok: false, text: t('settings.password.error.mismatch') });
      return;
    }
    setBusy(true);
    setStatus(null);
    try {
      const result = await changePassword(current, next, totp);
      // Other tabs of this browser share the new cookie but not the new CSRF token.
      postSession({ type: 'unlocked' });
      reset(false);
      setStatus({
        ok: true,
        text:
          result.sessions_ended > 0
            ? t('settings.password.done', { count: result.sessions_ended })
            : t('settings.password.doneAlone'),
      });
    } catch (err) {
      setStatus({ ok: false, text: errorText(err, t) });
      setTotp('');
    } finally {
      setBusy(false);
    }
  }

  const score = strength(next, username);
  const ready = current.length > 0 && next.length >= 12 && again.length > 0 && totp.length === 6;
  const kind = show ? 'text' : 'password';

  return (
    <section className="panel acct-sec" aria-labelledby={`${id}-t`}>
      <h2 id={`${id}-t`}>{t('settings.password.title')}</h2>
      <p className="muted">{t('settings.password.lead')}</p>
      {!open ? (
        <div className="acct-actions">
          <button
            type="button"
            className="btn-soft"
            onClick={() => {
              setStatus(null);
              reset(true);
            }}
          >
            <KeyRound aria-hidden="true" />
            {t('settings.password.open')}
          </button>
        </div>
      ) : (
        <form className="acct-form pw-form" onSubmit={submit} noValidate>
          {/* Lets password managers file the new password under the right account. */}
          <input type="text" name="username" autoComplete="username" value={username} readOnly hidden />
          <label>
            {t('settings.password.current')}
            <input
              type={kind}
              autoComplete="current-password"
              maxLength={256}
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
            />
          </label>
          <label>
            {t('settings.password.next')}
            <input
              type={kind}
              autoComplete="new-password"
              maxLength={256}
              value={next}
              aria-describedby={`${id}-rules ${id}-meter`}
              onChange={(e) => setNext(e.target.value)}
            />
          </label>
          <div className="pw-meter" id={`${id}-meter`} aria-live="polite">
            <span className="pw-bars" aria-hidden="true">
              {[0, 1, 2, 3].map((bar) => (
                <i key={bar} className={next && bar < Math.max(1, score) ? `on s${score}` : ''} />
              ))}
            </span>
            <span>{next ? `${t('settings.password.strength.label')}: ${t(`settings.password.strength.${score}`)}` : ''}</span>
          </div>
          <p className="muted pw-rules" id={`${id}-rules`}>
            {t('settings.password.rules')}
          </p>
          <label>
            {t('settings.password.again')}
            <input
              type={kind}
              autoComplete="new-password"
              maxLength={256}
              value={again}
              onChange={(e) => setAgain(e.target.value)}
            />
          </label>
          <label className="pw-show">
            <input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} />
            {t('settings.password.show')}
          </label>
          <label>
            {t('settings.password.totp')}
            <input
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={6}
              value={totp}
              onChange={(e) => setTotp(e.target.value.replace(/\D/g, '').slice(0, 6))}
            />
          </label>
          <div className="acct-actions">
            <button type="submit" disabled={busy || !ready}>
              {busy ? t('settings.password.saving') : t('settings.password.save')}
            </button>
            <button type="button" className="btn-soft" onClick={() => reset(false)} disabled={busy}>
              {t('settings.password.cancel')}
            </button>
          </div>
        </form>
      )}
      {status && (
        <p role={status.ok ? 'status' : 'alert'} className={status.ok ? 'acct-ok' : 'error'}>
          {status.text}
        </p>
      )}
    </section>
  );
}
