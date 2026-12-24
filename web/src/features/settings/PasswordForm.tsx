// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Đổi mật khẩu" (round 12 S3): current password and a fresh two-factor code; the new one at
// least 12 characters, with a strength bar, and the server refuses common passwords. Every
// other device is signed out; other tabs of this browser pick up the new CSRF token.
// M12 (owner, 02/12): the button sits in the account card; the form opens in its own dialog
// over a blurred page.
import { KeyRound, X } from 'lucide-react';
import { type FormEvent, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import type { TFunction } from 'i18next';

import { ApiError } from '../../api';
import { useDialogKeys } from '../learning/dialog';
import { postSession } from '../../auth/sessionChannel';
import { useTwoFactorOn } from '../../auth/twoFactor';
import { changePassword } from './settingsApi';
import { strength } from './strength';
import { PhoneItem } from '../../ui/phoneKit';
import { useErrorsInView, useLeave } from '../../ui/Sheet';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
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

/** "Đổi mật khẩu" in the account card, and the dialog it opens. */
export function PasswordForm({ username }: { username: string }) {
  const { t } = useTranslation();
  const [open, setOpen] = useKept('password.open', false);
  const [done, setDone] = useState<string | null>(null);
  const phone = usePhone();
  const start = () => {
    setDone(null);
    setOpen(true);
  };
  return (
    <>
      {phone ? (
        <PhoneItem icon={KeyRound} title={t('settings.password.open')} go onOpen={start} />
      ) : (
        <button type="button" className="secondary" onClick={start}>
          <KeyRound aria-hidden="true" />
          {t('settings.password.open')}
        </button>
      )}
      {done && (
        <p role="status" className="acct-ok acct-card-status">
          {done}
        </p>
      )}
      {open && (
        <PasswordDialog
          username={username}
          onClose={() => setOpen(false)}
          onDone={(text) => {
            setOpen(false);
            setDone(text);
          }}
        />
      )}
    </>
  );
}

function PasswordDialog({
  username,
  onClose,
  onDone,
}: {
  username: string;
  onClose: () => void;
  onDone: (text: string) => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const first = useRef<HTMLInputElement>(null);
  const [current, setCurrent] = useKept('password.current', '');
  const [next, setNext] = useKept('password.next', '');
  const [again, setAgain] = useKept('password.again', '');
  const [totp, setTotp] = useKept('password.code', '');
  const twoFactor = useTwoFactorOn();
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useKeptNote<{ ok: boolean; text: string } | null>('password.current.status', null);

  // Esc closes (not while saving), Tab stays inside, the focus goes back to the button.
  const leave = useLeave([current, next, again, totp].some((text) => text !== ''), onClose);
  useDialogKeys(box, first, () => {
    if (!busy) leave();
  });
  useErrorsInView(box, phone);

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
      onDone(
        result.sessions_ended > 0
          ? t('settings.password.done', { count: result.sessions_ended })
          : t('settings.password.doneAlone'),
      );
      return;
    } catch (err) {
      setStatus({ ok: false, text: errorText(err, t) });
      setTotp('');
    } finally {
      setBusy(false);
    }
  }

  const score = strength(next, username);
  const ready = current.length > 0 && next.length >= 12 && again.length > 0 && (!twoFactor || totp.length === 6);
  const kind = show ? 'text' : 'password';

  return createPortal(
    <div
      className="key-scrim pw-scrim"
      onPointerDown={(event) => {
        // A press on the blurred page (not in the dialog) closes it, unless it is saving.
        if (event.target === event.currentTarget && !busy) leave();
      }}
    >
      <div className="key-dialog pw-dialog" role="dialog" aria-modal="true" aria-labelledby={`${id}-t`} aria-describedby={`${id}-lead`} ref={box} tabIndex={-1}>
        <div className="key-dialog-head">
          <h2 id={`${id}-t`}>
            <KeyRound aria-hidden="true" />
            {t('settings.password.open')}
          </h2>
          <button type="button" className="icon-btn" onClick={onClose} disabled={busy} aria-label={t('settings.password.cancel')}>
            <X aria-hidden="true" />
          </button>
        </div>
        <div className="key-dialog-body pw-body">
        <p className="muted" id={`${id}-lead`}>{t(twoFactor ? 'settings.password.lead' : 'settings.password.leadNoCode')}</p>
        <form className="acct-form pw-form" onSubmit={submit} noValidate>
          {/* Lets password managers file the new password under the right account. */}
          <input type="text" name="username" autoComplete="username" value={username} readOnly hidden />
          <label>
            {t('settings.password.current')}
            <input
              ref={first}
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
          {twoFactor && (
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
          )}
          <div className="acct-actions">
            <button type="submit" disabled={busy || !ready}>
              {busy ? t('settings.password.saving') : t('settings.password.save')}
            </button>
            <button type="button" className="secondary" onClick={onClose} disabled={busy}>
              {t('settings.password.cancel')}
            </button>
          </div>
        </form>
        {status && (
          <p role={status.ok ? 'status' : 'alert'} className={status.ok ? 'acct-ok' : 'error'}>
            {status.text}
          </p>
        )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
