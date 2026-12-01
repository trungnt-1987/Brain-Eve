// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Cài đặt > Tài khoản và bảo mật (M9 PR9, round 12 S2: the old Account page moved here):
// who is signed in, the password (S3), auto-lock time and the quick-unlock PIN (M9 PR2),
// the signed-in devices (S4) and the security log (S5). The lock time and the PIN live on
// the server, so every device follows them (decision round 2: one PIN for all devices).
import { KeyRound, Lock, LogOut } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError, getSession, removePin, saveLockMinutes, type SessionInfo, setPin } from '../../api';
import { DeviceList } from './DeviceList';
import { PasswordForm } from './PasswordForm';
import { SecurityLog } from './SecurityLog';
import './i18n';

const LOCK_CHOICES = [5, 10, 15, 30, 60];

interface Props {
  session: SessionInfo;
  onSignOut: () => void;
  onLock: () => void;
  onSessionChange: (session: SessionInfo) => void;
}

function errorKey(err: unknown): string {
  if (!(err instanceof ApiError)) return 'generic';
  return ['weak_pin', 'wrong_code', 'account_locked', 'rate_limited'].includes(err.code) ? err.code : 'generic';
}

export function AccountSection({ session, onSignOut, onLock, onSessionChange }: Props) {
  const { t } = useTranslation();
  const role = t(`shell.role.${session.role === 'owner' ? 'owner' : 'other'}`);
  return (
    <>
      <h2 className="visually-hidden">{t('settings.sections.account')}</h2>
      <section className="panel" aria-labelledby="acct-who">
        <div className="acct-card">
          <span className="acct-avatar" aria-hidden="true">
            {session.username.slice(0, 1).toUpperCase()}
          </span>
          <div className="acct-name">
            <b id="acct-who">{session.username}</b>
            <small>{role}</small>
          </div>
          <button type="button" className="btn-soft acct-out" onClick={onLock}>
            <Lock aria-hidden="true" />
            {t('account.lockNow')}
          </button>
          <button type="button" className="btn-soft" onClick={onSignOut}>
            <LogOut aria-hidden="true" />
            {t('home.logout')}
          </button>
        </div>
      </section>
      <PasswordForm username={session.username} />
      <LockTime session={session} onSessionChange={onSessionChange} />
      <PinSettings session={session} onSessionChange={onSessionChange} />
      <DeviceList />
      <SecurityLog />
    </>
  );
}

function LockTime({ session, onSessionChange }: Pick<Props, 'session' | 'onSessionChange'>) {
  const { t } = useTranslation();
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const choices = LOCK_CHOICES.includes(session.lock_minutes)
    ? LOCK_CHOICES
    : [...LOCK_CHOICES, session.lock_minutes].sort((a, b) => a - b);

  async function change(minutes: number) {
    setStatus(null);
    try {
      onSessionChange(await saveLockMinutes(minutes));
      setStatus({ ok: true, text: t('account.saved') });
    } catch {
      setStatus({ ok: false, text: t('account.error.generic') });
    }
  }

  return (
    <section className="panel acct-sec" aria-labelledby="acct-lock">
      <h2 id="acct-lock">{t('account.lockTitle')}</h2>
      <p className="muted">{t('account.lockLead')}</p>
      <label className="acct-inline">
        {t('account.lockAfter')}
        <select value={session.lock_minutes} onChange={(e) => void change(Number(e.target.value))}>
          {choices.map((m) => (
            <option key={m} value={m}>
              {t('account.minutes', { count: m })}
            </option>
          ))}
        </select>
      </label>
      {status && (
        <p role={status.ok ? 'status' : 'alert'} className={status.ok ? 'acct-ok' : 'error'}>
          {status.text}
        </p>
      )}
    </section>
  );
}

function PinSettings({ session, onSessionChange }: Pick<Props, 'session' | 'onSessionChange'>) {
  const { t } = useTranslation();
  const [mode, setMode] = useState<'idle' | 'set' | 'remove'>('idle');
  const [pin, setPinValue] = useState('');
  const [again, setAgain] = useState('');
  const [totp, setTotp] = useState('');
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const digits = (value: string) => value.replace(/\D/g, '').slice(0, 6);

  function reset(next: typeof mode) {
    setMode(next);
    setPinValue('');
    setAgain('');
    setTotp('');
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (mode === 'set' && pin !== again) {
      setStatus({ ok: false, text: t('account.error.mismatch') });
      return;
    }
    setBusy(true);
    setStatus(null);
    try {
      if (mode === 'set') await setPin(pin, totp);
      else await removePin(totp);
      const fresh = await getSession();
      if (fresh) onSessionChange(fresh);
      setStatus({ ok: true, text: t(mode === 'set' ? 'account.pinSaved' : 'account.pinRemoved') });
      reset('idle');
    } catch (err) {
      const minutes = Math.max(1, Math.ceil(((err instanceof ApiError && err.retryAfter) || 60) / 60));
      setStatus({ ok: false, text: t(`account.error.${errorKey(err)}`, { minutes }) });
      setTotp('');
    } finally {
      setBusy(false);
    }
  }

  const ready = mode === 'set' ? pin.length === 6 && again.length === 6 && totp.length === 6 : totp.length === 6;

  return (
    <section className="panel acct-sec" aria-labelledby="acct-pin">
      <h2 id="acct-pin">{t('account.pinTitle')}</h2>
      <p className="acct-state">
        <KeyRound aria-hidden="true" />
        {session.pin_set ? t('account.pinOn') : t('account.pinOff')}
      </p>
      <p className="muted">{t('account.pinLead', { count: session.quick_unlock_days })}</p>
      {session.quick_unlock_days === 0 && <p className="muted">{t('account.pinServerOff')}</p>}
      {mode === 'idle' ? (
        <div className="acct-actions">
          <button type="button" className="btn-soft" onClick={() => reset('set')}>
            {session.pin_set ? t('account.changePin') : t('account.setPin')}
          </button>
          {session.pin_set && (
            <button type="button" className="btn-soft" onClick={() => reset('remove')}>
              {t('account.removePin')}
            </button>
          )}
        </div>
      ) : (
        <form className="acct-form" onSubmit={submit} noValidate>
          {mode === 'set' && (
            <>
              <label>
                {t('account.newPin')}
                <input
                  type="password"
                  inputMode="numeric"
                  autoComplete="new-password"
                  maxLength={6}
                  value={pin}
                  onChange={(e) => setPinValue(digits(e.target.value))}
                />
              </label>
              <label>
                {t('account.confirmPin')}
                <input
                  type="password"
                  inputMode="numeric"
                  autoComplete="new-password"
                  maxLength={6}
                  value={again}
                  onChange={(e) => setAgain(digits(e.target.value))}
                />
              </label>
            </>
          )}
          <label>
            {t('account.totp')}
            <input
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={6}
              value={totp}
              onChange={(e) => setTotp(digits(e.target.value))}
            />
          </label>
          <div className="acct-actions">
            <button type="submit" disabled={busy || !ready}>
              {mode === 'set' ? t('account.savePin') : t('account.removePin')}
            </button>
            <button type="button" className="btn-soft" onClick={() => reset('idle')}>
              {t('account.cancel')}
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
