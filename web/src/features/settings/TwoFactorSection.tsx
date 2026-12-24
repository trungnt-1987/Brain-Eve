// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Cài đặt > Tài khoản và bảo mật > Xác thực 2 lớp (v0.0.3 Đợt 5, 5B): optional, turned on
// with the password, a QR code and one code; off with the password and a current or recovery
// code; recovery codes renewed with the password (as ma_nguon-mau /auth/2fa/*).
import '../../components/recovery.css';
import { ShieldCheck, ShieldOff } from 'lucide-react';
import { type FormEvent, useId, useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { TFunction } from 'i18next';

import {
  ApiError,
  disableTwoFactor,
  enableTwoFactor,
  renewRecoveryCodes,
  type SessionInfo,
  startTwoFactor,
  type TwoFactorStart,
} from '../../api';
import { RecoveryCodes } from '../../components/RecoveryCodes';
import { useUnsaved } from '../../ui/Sheet';
import { useKept, useKeptAnswer, useKeptNote } from '../../ui/useKept';
import './i18n';

interface Props {
  session: SessionInfo;
  onSessionChange: (session: SessionInfo) => void;
}

type Step =
  | { kind: 'idle' }
  | { kind: 'password'; then: 'start' | 'renew' }
  | { kind: 'scan'; start: TwoFactorStart }
  | { kind: 'codes'; codes: string[] }
  | { kind: 'off' };

const LOW = 3;

function errorText(err: unknown, t: TFunction): string {
  if (!(err instanceof ApiError)) return t('settings.twoFactor.error.generic');
  const minutes = Math.max(1, Math.ceil((err.retryAfter ?? 60) / 60));
  const known = ['wrong_password', 'wrong_code', 'two_factor_expired', 'two_factor_state', 'account_locked', 'rate_limited'];
  return t(`settings.twoFactor.error.${known.includes(err.code) ? err.code : 'generic'}`, { minutes });
}

export function TwoFactorSection({ session, onSessionChange }: Props) {
  const { t } = useTranslation();
  const id = useId();
  const [step, setStep] = useKeptAnswer<Step>('twoFactor.step', { kind: 'idle' });
  const [password, setPassword] = useKept('twoFactor.password', '');
  const [code, setCode] = useKept('twoFactor.code', '');
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useKeptNote<{ ok: boolean; text: string } | null>('twoFactor.step.status', null);
  const on = Boolean(session.two_factor);
  const left = session.recovery_left ?? 0;

  // The codes are shown once: closing their sheet by accident would lose them.
  useUnsaved(step.kind === 'codes');

  function go(next: Step) {
    setStep(next);
    setPassword('');
    setCode('');
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setStatus(null);
    try {
      await action();
    } catch (err) {
      setStatus({ ok: false, text: errorText(err, t) });
      setCode('');
    } finally {
      setBusy(false);
    }
  }

  function submitPassword(event: FormEvent, then: 'start' | 'renew') {
    event.preventDefault();
    void run(async () => {
      if (then === 'start') {
        go({ kind: 'scan', start: await startTwoFactor(password) });
      } else {
        const { recovery_codes: codes, ...next } = await renewRecoveryCodes(password);
        onSessionChange(next);
        go({ kind: 'codes', codes });
        setStatus({ ok: true, text: t('settings.twoFactor.renewed') });
      }
    });
  }

  function submitCode(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      const { recovery_codes: codes, ...next } = await enableTwoFactor(code);
      onSessionChange(next);
      go({ kind: 'codes', codes });
      setStatus({ ok: true, text: t('settings.twoFactor.enabled') });
    });
  }

  function submitOff(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      onSessionChange(await disableTwoFactor(password, code.trim()));
      go({ kind: 'idle' });
      setStatus({ ok: true, text: t('settings.twoFactor.disabled') });
    });
  }

  const cancel = (
    <button type="button" className="secondary" disabled={busy} onClick={() => go({ kind: 'idle' })}>
      {t('settings.twoFactor.cancel')}
    </button>
  );

  return (
    <section className="panel acct-sec" aria-labelledby={`${id}-t`}>
      <h3 id={`${id}-t`}>{t('settings.twoFactor.title')}</h3>
      <p className="acct-state">
        {on ? <ShieldCheck aria-hidden="true" /> : <ShieldOff aria-hidden="true" />}
        {on ? t('settings.twoFactor.on') : t('settings.twoFactor.off')}
      </p>
      <p className="muted">{on ? t('settings.twoFactor.leadOn') : t('settings.twoFactor.leadOff')}</p>
      {on || left > 0 ? (
        <p className={left < LOW ? 'error' : 'muted'}>
          {t('settings.twoFactor.left', { count: left })}
          {left < LOW && ` ${t('settings.twoFactor.low')}`}
        </p>
      ) : (
        <p className="muted">{t('settings.twoFactor.noCodes')}</p>
      )}

      {step.kind === 'idle' && (
        <div className="acct-actions">
          <button type="button" className="secondary" onClick={() => go({ kind: 'password', then: 'renew' })}>
            {t('settings.twoFactor.renew')}
          </button>
          {on ? (
            <button type="button" className="secondary" onClick={() => go({ kind: 'off' })}>
              {t('settings.twoFactor.turnOff')}
            </button>
          ) : (
            <button type="button" onClick={() => go({ kind: 'password', then: 'start' })}>
              {t('settings.twoFactor.turnOn')}
            </button>
          )}
        </div>
      )}

      {step.kind === 'password' && (
        <form className="acct-form" onSubmit={(e) => submitPassword(e, step.then)} noValidate>
          <label>
            {t('settings.twoFactor.password')}
            <input
              type="password"
              autoComplete="current-password"
              autoFocus
              maxLength={256}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          <div className="acct-actions">
            <button type="submit" disabled={busy || !password}>
              {t('settings.twoFactor.next')}
            </button>
            {cancel}
          </div>
        </form>
      )}

      {step.kind === 'scan' && (
        <form className="acct-form" onSubmit={submitCode} noValidate>
          <p>{t('settings.twoFactor.scan')}</p>
          <img className="two-factor-qr" src={step.start.qr} alt={t('settings.twoFactor.qrAlt')} />
          <p className="muted">{t('settings.twoFactor.manual')}</p>
          <p className="two-factor-secret">{step.start.secret}</p>
          <label>
            {t('settings.twoFactor.code')}
            <input
              inputMode="numeric"
              autoComplete="one-time-code"
              autoFocus
              maxLength={6}
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
            />
          </label>
          <div className="acct-actions">
            <button type="submit" disabled={busy || code.length !== 6}>
              {t('settings.twoFactor.confirm')}
            </button>
            {cancel}
          </div>
        </form>
      )}

      {step.kind === 'codes' && <RecoveryCodes codes={step.codes} onDone={() => go({ kind: 'idle' })} />}

      {step.kind === 'off' && (
        <form className="acct-form" onSubmit={submitOff} noValidate>
          <p className="error">{t('settings.twoFactor.offWarn')}</p>
          <label>
            {t('settings.twoFactor.password')}
            <input
              type="password"
              autoComplete="current-password"
              autoFocus
              maxLength={256}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          <label>
            {t('settings.twoFactor.offCode')}
            <input
              autoComplete="one-time-code"
              autoCapitalize="characters"
              spellCheck={false}
              maxLength={20}
              value={code}
              onChange={(e) => setCode(e.target.value)}
            />
          </label>
          <div className="acct-actions">
            <button type="submit" className="set-danger" disabled={busy || !password || code.trim().length < 6}>
              {t('settings.twoFactor.turnOff')}
            </button>
            {cancel}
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
