// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Thiết bị đang đăng nhập" (round 12 S4): every signed-in browser with its kind, IP, sign-in
// time and last use; sign one out, or every other one. A device that signed in after this one
// needs a fresh two-factor code, so a stolen older session cannot keep signing the owner out
// (independent review of PR9, M1; Trung's choice 28/11). Older ones go with a plain "yes". The
// device in use signs out from the account card instead. The server logs each action.
import { Laptop, LogOut, Monitor, Smartphone, Tablet } from 'lucide-react';
import { type FormEvent, useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { TFunction } from 'i18next';

import { ApiError } from '../../api';
import { useTwoFactorOn } from '../../auth/twoFactor';
import { StepUpField, stepUpReady } from '../../components/StepUpField';
import { formatDateTime } from '../../ui/datetime';
import { useDisplay } from '../../ui/display';
import { useKept, useKeptNote } from '../../ui/useKept';
import { type DeviceKind, listDevices, type SignedInDevice, signOutDevice, signOutOtherDevices } from './settingsApi';
import './i18n';

const ICONS: Record<DeviceKind, typeof Laptop> = {
  phone: Smartphone,
  tablet: Tablet,
  desktop: Laptop,
  unknown: Monitor,
};

export function deviceName(device: Pick<SignedInDevice['device'], 'browser' | 'os'>, t: TFunction): string {
  const { browser, os } = device;
  if (browser && os) return t('settings.devices.on', { browser, os });
  return browser ?? os ?? t('settings.devices.unknownDevice');
}

function errorText(err: unknown, t: TFunction): string {
  if (!(err instanceof ApiError)) return t('settings.devices.failed');
  if (err.code === 'wrong_code') return t('settings.devices.wrongCode');
  if (err.code === 'wrong_secret') return t('totp.wrongSecret');
  if (err.code === 'not_found') return t('settings.devices.gone');
  if (err.code === 'totp_required') return t('settings.devices.codeNow');
  if (err.code === 'account_locked' || err.code === 'rate_limited') {
    return t(`settings.devices.${err.code}`, { minutes: Math.max(1, Math.ceil((err.retryAfter ?? 60) / 60)) });
  }
  return t('settings.devices.failed');
}

/** What the confirm box is about to do: one device, or every other one. */
type Pending = { kind: 'one'; device: SignedInDevice; name: string } | { kind: 'others' };

export function DeviceList() {
  const { t } = useTranslation();
  useDisplay(); // dates follow the chosen format and time zone
  const twoFactor = useTwoFactorOn();
  const id = useId();
  const [devices, setDevices] = useState<SignedInDevice[] | null>(null);
  const [limit, setLimit] = useState<number | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useKept<Pending | null>('devices.pending', null);
  const [code, setCode] = useKept('devices.code', '');
  // The server asked for a code the list did not expect (a device signed in again meanwhile).
  const [forceCode, setForceCode] = useKept('devices.forceCode', false);
  const [status, setStatus] = useKeptNote<{ ok: boolean; text: string } | null>('devices.pending.status', null);

  // Each bump asks the server for the list again (after a sign-out, or "Thử lại").
  const [round, setRound] = useState(0);
  const reload = () => setRound((n) => n + 1);

  useEffect(() => {
    let live = true;
    listDevices()
      .then((list) => {
        if (!live) return;
        setDevices(list.sessions);
        setLimit(list.limit);
        setFailed(false);
      })
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, [round]);

  // The code box gets the focus when it opens. Without a code the question does, not the
  // sign-out button: a second Enter (double press, key repeat) must not sign devices out
  // before the owner has read the question (review of PR9 delta, L4).
  const codeInput = useRef<HTMLInputElement>(null);
  const questionText = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (!pending) return;
    (codeInput.current ?? questionText.current)?.focus({ preventScroll: true });
  }, [pending, forceCode]);

  function ask(next: Pending | null) {
    setPending(next);
    setCode('');
    setForceCode(false);
    setStatus(null);
  }

  const needsCode =
    forceCode ||
    (pending?.kind === 'one'
      ? pending.device.needs_code
      : pending?.kind === 'others' && (devices ?? []).some((d) => !d.current && d.needs_code));

  async function confirm(event: FormEvent) {
    event.preventDefault();
    if (!pending) return;
    setBusy(true);
    setStatus(null);
    try {
      let count = 1;
      const totp = needsCode ? code : null;
      if (pending.kind === 'one') await signOutDevice(pending.device.ref, totp);
      else count = await signOutOtherDevices(totp);
      setStatus({ ok: true, text: t('settings.devices.ended', { count }) });
      setPending(null);
      reload();
    } catch (err) {
      setStatus({ ok: false, text: errorText(err, t) });
      if (err instanceof ApiError && err.code === 'not_found') {
        setPending(null);
        reload();
      }
      if (err instanceof ApiError && err.code === 'totp_required') {
        setForceCode(true);
        reload();
      }
    } finally {
      setCode('');
      setBusy(false);
    }
  }

  const others = devices?.filter((d) => !d.current).length ?? 0;
  const question =
    pending?.kind === 'one' ? t('settings.devices.confirmOne', { name: pending.name }) : t('settings.devices.confirmOthers');
  const why = pending?.kind === 'one' ? t('settings.devices.whyCodeOne') : t('settings.devices.whyCodeOthers');

  const confirmBox = pending && (
    <form className="dev-confirm" aria-label={question} onSubmit={confirm} noValidate>
      <p tabIndex={-1} ref={questionText}>
        {question}
      </p>
      {needsCode && (
        <>
          <p className="muted" id={`${id}-why`}>
            {why}
          </p>
          <StepUpField
            codeLabel={t('settings.devices.code')}
            describedBy={`${id}-why`}
            value={code}
            inputRef={codeInput}
            onChange={setCode}
          />
        </>
      )}
      <div className="acct-actions">
        <button
          type="submit"
          className="set-danger"
          disabled={busy || (needsCode && !stepUpReady(code, twoFactor))}
        >
          {t('settings.devices.confirm')}
        </button>
        <button type="button" className="secondary" disabled={busy} onClick={() => ask(null)}>
          {t('settings.devices.cancel')}
        </button>
      </div>
    </form>
  );

  return (
    <section className="panel acct-sec dev-sec" aria-labelledby={`${id}-t`}>
      <h3 id={`${id}-t`}>{t('settings.devices.title')}</h3>
      <p className="muted">{t('settings.devices.lead')}</p>
      {limit !== null && <p className="muted">{t('settings.devices.limit', { count: limit })}</p>}
      {devices === null && !failed && (
        <p className="muted" role="status">
          {t('settings.devices.loading')}
        </p>
      )}
      {failed && (
        <p className="error" role="alert">
          {t('settings.devices.error')}{' '}
          <button type="button" className="set-link" onClick={reload}>
            {t('settings.devices.retry')}
          </button>
        </p>
      )}
      {devices && (
        <ul className="dev-list">
          {devices.map((device) => {
            const Icon = ICONS[device.device.kind];
            const name = deviceName(device.device, t);
            const asking = pending?.kind === 'one' && pending.device.ref === device.ref;
            return (
              <li key={device.ref} className={device.current ? 'dev-row here' : 'dev-row'}>
                <div className="dev-line">
                  <Icon className="dev-icon" aria-hidden="true" />
                  <div className="dev-main">
                    <span className="dev-name">
                      <b>{name}</b>
                      <span className="dev-kind">{t(`settings.devices.kind.${device.device.kind}`)}</span>
                      {device.current && <span className="dev-tag">{t('settings.devices.thisDevice')}</span>}
                      {device.locked && !device.current && (
                        <span className="dev-tag muted-tag">{t('settings.devices.locked')}</span>
                      )}
                    </span>
                    <span className="dev-meta">
                      {device.ip && <span>{t('settings.devices.ip', { ip: device.ip })}</span>}
                      <span>{t('settings.devices.signedIn', { when: formatDateTime(device.authenticated_at ?? device.created_at) })}</span>
                      <span>{t('settings.devices.lastSeen', { when: formatDateTime(device.last_seen_at) })}</span>
                    </span>
                  </div>
                  {!device.current && !asking && (
                    <button
                      type="button"
                      className="secondary"
                      disabled={busy}
                      aria-label={t('settings.devices.signOutNamed', { name })}
                      onClick={() => ask({ kind: 'one', device, name })}
                    >
                      <LogOut aria-hidden="true" />
                      {t('settings.devices.signOut')}
                    </button>
                  )}
                </div>
                {asking && confirmBox}
              </li>
            );
          })}
        </ul>
      )}
      {devices && others === 0 && <p className="muted">{t('settings.devices.none')}</p>}
      {devices && others > 0 && pending?.kind !== 'others' && (
        <div className="acct-actions">
          <button type="button" className="secondary" disabled={busy} onClick={() => ask({ kind: 'others' })}>
            {t('settings.devices.signOutOthers')}
          </button>
        </div>
      )}
      {pending?.kind === 'others' && confirmBox}
      {status && (
        <p role={status.ok ? 'status' : 'alert'} className={status.ok ? 'acct-ok' : 'error'}>
          {status.text}
        </p>
      )}
    </section>
  );
}
