// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Cài đặt > Tài khoản và bảo mật (M9 PR9, round 12 S2: the old Account page moved here):
// who is signed in, the password (S3), auto-lock time and the quick-unlock PIN (M9 PR2),
// the signed-in devices (S4) and the security log (S5). The lock time and the PIN live on
// the server, so every device follows them (decision round 2: one PIN for all devices).
// M12 (owner, 02/12): "Đổi mật khẩu" moved into the account card in place of "Khoá ngay" (lock
// stays in the sidebar foot and the top bar) and opens a dialog; auto-lock is a row of choices
// with an on/off switch at the end (off = never lock, needs a TOTP code); every card takes the
// full width.
import { KeyRound, LogOut } from 'lucide-react';
import { type FormEvent, useId, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError, getSession, removePin, saveLockMinutes, type SessionInfo, setPin } from '../../api';
import { Segmented } from './parts';
import { DeviceList } from './DeviceList';
import { PasswordForm } from './PasswordForm';
import { SecurityLog } from './SecurityLog';
import './i18n';

const LOCK_CHOICES = [5, 10, 15, 30, 60];
/** The time picked before auto-lock was switched off, so switching it on again brings it back. */
const LAST_LOCK_KEY = 'eve.lock.last';

function readLastLock(): number {
  try {
    const value = Number(window.localStorage.getItem(LAST_LOCK_KEY));
    return value >= 5 && value <= 60 ? value : 15;
  } catch {
    return 15;
  }
}

function rememberLock(minutes: number): void {
  try {
    window.localStorage.setItem(LAST_LOCK_KEY, String(minutes));
  } catch {
    // ignore: switching on again just starts from 15 minutes
  }
}

interface Props {
  session: SessionInfo;
  onSignOut: () => void;
  onSessionChange: (session: SessionInfo) => void;
}

function errorKey(err: unknown): string {
  if (!(err instanceof ApiError)) return 'generic';
  return ['weak_pin', 'wrong_code', 'account_locked', 'rate_limited'].includes(err.code) ? err.code : 'generic';
}

export function AccountSection({ session, onSignOut, onSessionChange }: Props) {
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
          <div className="acct-card-actions">
            <PasswordForm username={session.username} />
            <button type="button" className="btn-soft" onClick={onSignOut}>
              <LogOut aria-hidden="true" />
              {t('home.logout')}
            </button>
          </div>
        </div>
      </section>
      <LockTime session={session} onSessionChange={onSessionChange} />
      <PinSettings session={session} onSessionChange={onSessionChange} />
      <DeviceList />
      <SecurityLog />
    </>
  );
}

function LockTime({ session, onSessionChange }: Pick<Props, 'session' | 'onSessionChange'>) {
  const { t } = useTranslation();
  const id = useId();
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  // Switching off asks for a fresh TOTP code first (M12 security review).
  const [asking, setAsking] = useState(false);
  const [totp, setTotp] = useState('');
  const on = session.lock_minutes > 0;
  // While off, the row shows (greyed) the time that comes back when switched on.
  const shown = on ? session.lock_minutes : readLastLock();
  const choices = LOCK_CHOICES.includes(shown) ? LOCK_CHOICES : [...LOCK_CHOICES, shown].sort((a, b) => a - b);

  async function change(minutes: number, code?: string) {
    setStatus(null);
    setBusy(true);
    try {
      // Remember the time in use, so switching back on restores it.
      const keep = minutes > 0 ? minutes : session.lock_minutes;
      if (keep > 0) rememberLock(keep);
      onSessionChange(await saveLockMinutes(minutes, code));
      setStatus({ ok: true, text: t(minutes > 0 ? 'account.saved' : 'account.lockOffSaved') });
      setAsking(false);
    } catch (err) {
      const minutesLeft = Math.max(1, Math.ceil(((err instanceof ApiError && err.retryAfter) || 60) / 60));
      setStatus({ ok: false, text: t(`account.error.${errorKey(err)}`, { minutes: minutesLeft }) });
    } finally {
      setTotp('');
      setBusy(false);
    }
  }

  function confirmOff(event: FormEvent) {
    event.preventDefault();
    void change(0, totp);
  }

  return (
    <section className="panel acct-sec" aria-labelledby={`${id}-t`}>
      <h2 id={`${id}-t`}>{t('account.lockTitle')}</h2>
      <p className="muted">{t('account.lockLead')}</p>
      <div className={on ? 'acct-lock-row' : 'acct-lock-row off'}>
        <span className="acct-lock-label" id={`${id}-l`}>
          {t('account.lockAfter')}
        </span>
        <Segmented
          name={`${id}-m`}
          labelId={`${id}-l`}
          value={String(shown)}
          disabled={!on || busy}
          options={choices.map((m) => ({ value: String(m), label: t('account.minutes', { count: m }) }))}
          onChange={(value) => void change(Number(value))}
        />
        {(session.allow_no_lock || !on) && (
          <label className="acct-lock-switch">
            <span className="switch">
              <input
                type="checkbox"
                role="switch"
                aria-label={t('account.lockTitle')}
                checked={on && !asking}
                disabled={busy}
                aria-describedby={on ? undefined : `${id}-w`}
                onChange={(e) => {
                  if (e.target.checked) {
                    setAsking(false);
                    void change(readLastLock());
                  } else {
                    setStatus(null);
                    setTotp('');
                    setAsking(true);
                  }
                }}
              />
              <span aria-hidden="true" />
            </span>
            {t(on && !asking ? 'account.lockOn' : 'account.lockOff')}
          </label>
        )}
      </div>
      {!session.allow_no_lock && on && <p className="muted">{t('account.lockOffForbidden')}</p>}
      {asking && on && (
        <form className="acct-form" onSubmit={confirmOff} noValidate>
          <p className="acct-warn">{t('account.lockOffWarn')}</p>
          <label>
            {t('account.lockOffTotp')}
            <input
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={6}
              value={totp}
              onChange={(e) => setTotp(e.target.value.replace(/\D/g, '').slice(0, 6))}
            />
          </label>
          <div className="acct-actions">
            <button type="submit" disabled={busy || totp.length !== 6}>
              {t('account.lockOffConfirm')}
            </button>
            <button type="button" className="btn-soft" onClick={() => setAsking(false)}>
              {t('account.cancel')}
            </button>
          </div>
        </form>
      )}
      {!on && (
        <p className="acct-warn" id={`${id}-w`}>
          {t('account.lockOffWarn')}
        </p>
      )}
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
