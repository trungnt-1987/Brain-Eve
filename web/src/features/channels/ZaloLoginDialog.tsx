// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// QR login of one Zalo personal account in a dialog over the dimmed page (M12a, like
// ma_nguon-mau's "Zalo Agent MCP"): the warning and an optional nickname first, then the QR
// code, polled every 1.5 s until the phone confirms. Closing the dialog cancels a login that
// was not finished, and an account that never logged in is not kept. Right after the channel is
// switched on (`autoStart`) the first step is skipped and the QR code is asked for at once.
import { CheckCircle2, LoaderCircle, QrCode, TriangleAlert, X } from 'lucide-react';
import { type ReactNode, type RefObject, useCallback, useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import type { TFunction } from 'i18next';

import { ApiError } from '../../api';
import { Sheet } from '../../ui/Sheet';
import { useKept } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { plainMessage } from '../chatbots/errors';
import { useDialogKeys } from '../learning/dialog';
import {
  type ZaloAccount,
  addZaloAccount,
  cancelZaloAccount,
  getZaloAccount,
  loginZaloAccount,
} from './api';

const POLL_MS = 1500;
const MAX_POLLS = 160; // 4 minutes; a Zalo QR code expires sooner
const CLOSE_AFTER_MS = 1800;

type Step = 'intro' | 'booting' | 'qr' | 'scanned' | 'done' | 'error';

/** Only a PNG data URL is shown (the server checks it too; defence in depth). */
function isQrImage(qr: string | null): qr is string {
  return typeof qr === 'string' && /^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(qr);
}

/** The words for a sidecar error code or a login that ended (qr_expired, duplicate...). */
export function zaloReason(
  reason: string | null | undefined,
  t: TFunction,
  values: Record<string, unknown> = {},
): string {
  return t(`channels.zalo.reasons.${reason ?? 'other'}`, {
    ...values,
    defaultValue: t('channels.zalo.reasons.other'),
  });
}

export function zaloError(err: unknown, t: TFunction): string {
  if (err instanceof ApiError) {
    const reason = typeof err.details.reason === 'string' ? err.details.reason : null;
    if (reason) return zaloReason(reason, t, err.details);
    return plainMessage(err.message);
  }
  return zaloReason(null, t);
}

function stepOf(account: ZaloAccount): Step {
  if (account.state === 'logged_in') return 'done';
  if (account.state === 'qr' && isQrImage(account.qr)) return 'qr';
  if (account.state === 'scanned') return 'scanned';
  if (account.state === 'error') return 'error';
  if (account.state === 'logged_out' && !account.login_running) return 'error';
  return 'booting';
}

/** `account`: log in again an account already in the list; none: add a new one. */
export function ZaloLoginDialog({
  account,
  autoStart = false,
  onClose,
}: {
  account?: ZaloAccount;
  autoStart?: boolean;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const box = useRef<HTMLDivElement>(null);
  const first = useRef<HTMLInputElement & HTMLButtonElement>(null);
  const [nickname, setNickname] = useKept('zalo.login.nickname', '');
  const [step, setStep] = useKept<Step>('zalo.login.step', 'intro');
  const [current, setCurrent] = useKept<ZaloAccount | null>('zalo.login.current', account ?? null);
  const [message, setMessage] = useKept<string | null>('zalo.login.message', null);
  // Drawn again after the phone was turned: the login that runs goes on.
  const started = useRef(step !== 'intro');
  const [busy, setBusy] = useState(autoStart && step === 'intro');
  const closing = useRef(false);
  // Closed while the request is on its way: close once it answers (and cancel what it made).
  const closeAfter = useRef(false);

  const close = useCallback(() => {
    if (closing.current) return;
    closing.current = true;
    if (busy) {
      closeAfter.current = true;
      return;
    }
    const target = current;
    // A login that has not finished is cancelled; the list reloads after either way.
    if (target && step !== 'done') {
      void cancelZaloAccount(target.id)
        .catch(() => undefined)
        .finally(onClose);
    } else {
      onClose();
    }
  }, [current, step, busy, onClose]);

  const show = useCallback((next: ZaloAccount) => {
    setCurrent(next);
    const nextStep = stepOf(next);
    setStep(nextStep);
    if (nextStep === 'error') setMessage(zaloReason(next.reason ?? 'login_failed', t));
  }, [setCurrent, setMessage, setStep, t]);

  async function start() {
    setBusy(true);
    setMessage(null);
    try {
      const next = current ? await loginZaloAccount(current.id) : await addZaloAccount(nickname);
      if (closeAfter.current) {
        void cancelZaloAccount(next.id)
          .catch(() => undefined)
          .finally(onClose);
        return;
      }
      setCurrent(next);
      setStep('booting');
    } catch (err) {
      if (closeAfter.current) {
        onClose();
        return;
      }
      setStep('error');
      setMessage(zaloError(err, t));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    if (!autoStart || started.current) return;
    started.current = true;
    box.current?.focus();
    void start();
  });

  // Poll while the login runs.
  const polling = step === 'booting' || step === 'qr' || step === 'scanned';
  const currentId = current?.id;
  useEffect(() => {
    if (!polling || !currentId) return undefined;
    let polls = 0;
    const timer = window.setInterval(() => {
      polls += 1;
      if (polls > MAX_POLLS) {
        window.clearInterval(timer);
        setStep('error');
        setMessage(zaloReason('timeout', t));
        return;
      }
      getZaloAccount(currentId, true)
        .then(show)
        .catch((err: unknown) => {
          window.clearInterval(timer);
          setStep('error');
          setMessage(zaloError(err, t));
        });
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [currentId, polling, setMessage, setStep, show, t]);

  // Logged in: show it for a moment, then close by itself.
  useEffect(() => {
    if (step !== 'done') return undefined;
    const timer = window.setTimeout(close, CLOSE_AFTER_MS);
    return () => window.clearTimeout(timer);
  }, [step, close]);

  const name = current?.nickname || current?.zalo_name || nickname.trim();
  const body = (
    <>
      {step === 'intro' && !autoStart && (
        <>
          <div className="za-box za-box-warn" role="note">
            <TriangleAlert aria-hidden="true" />
            <div>
              <p>{t('channels.zalo.warn')}</p>
              <p className="muted">{t('channels.zalo.dialog.risk')}</p>
            </div>
          </div>
          {account ? (
            <p className="za-who">
              {t('channels.zalo.dialog.again', { name: name || t('channels.zalo.noName') })}
            </p>
          ) : (
            <label className="za-field">
              <span>{t('channels.zalo.dialog.nickname')}</span>
              <input
                ref={first}
                type="text"
                maxLength={60}
                autoComplete="off"
                placeholder={t('channels.zalo.dialog.nicknamePh')}
                value={nickname}
                onChange={(e) => setNickname(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !busy) void start();
                }}
              />
            </label>
          )}
        </>
      )}
      {(step === 'booting' || (step === 'intro' && autoStart)) && (
        <p className="za-wait" role="status">
          <LoaderCircle className="za-spin" aria-hidden="true" />
          {t('channels.zalo.dialog.booting')}
        </p>
      )}
      {step === 'qr' && current && isQrImage(current.qr) && (
        <figure className="za-qr">
          <img src={current.qr} alt={t('channels.zalo.qrAlt')} width={240} height={240} />
          <figcaption>{t('channels.zalo.dialog.howto')}</figcaption>
        </figure>
      )}
      {step === 'scanned' && (
        <p className="za-wait" role="status">
          <LoaderCircle className="za-spin" aria-hidden="true" />
          {t('channels.zalo.dialog.scanned')}
        </p>
      )}
      {step === 'done' && (
        <p className="za-done" role="status">
          <CheckCircle2 aria-hidden="true" />
          {t('channels.zalo.dialog.done', { name: name || 'Zalo' })}
        </p>
      )}
      {step === 'error' && (
        <p className="error za-error" role="alert">
          {message}
        </p>
      )}
    </>
  );
  const foot = (
    <>
      <button type="button" className="secondary" onClick={close} disabled={busy}>
        {t('channels.zalo.dialog.close')}
      </button>
      {step === 'intro' && !autoStart && (
        <button
          ref={account ? first : undefined}
          type="button"
          disabled={busy}
          onClick={() => void start()}
        >
          {t('channels.zalo.dialog.start')}
        </button>
      )}
      {step === 'error' && (current || autoStart) && (
        <button
          type="button"
          disabled={busy}
          onClick={() => void start()}
        >
          {t('channels.zalo.dialog.retry')}
        </button>
      )}
    </>
  );
  if (phone) {
    return (
      <Sheet title={t('channels.zalo.dialog.title')} tall className="fold" closeLabel={t('channels.zalo.dialog.close')} unsaved={step === 'intro' && nickname.trim() !== ''} onClose={close}>
        <div className="sheet-text ph-one">{body}</div>
        <div className="ph-row ph-foot">{foot}</div>
      </Sheet>
    );
  }
  return (
    <LoginBox box={box} first={first} busy={busy} close={close} foot={foot}>
      {body}
    </LoginBox>
  );
}

/** The dialog of a tablet or a computer, over the dimmed page. */
function LoginBox({
  box,
  first,
  busy,
  close,
  foot,
  children,
}: {
  box: RefObject<HTMLDivElement | null>;
  first: RefObject<HTMLElement | null>;
  busy: boolean;
  close: () => void;
  foot: ReactNode;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const id = useId();
  useDialogKeys(box, first, close);
  return createPortal(
    <div
      className="za-scrim"
      onPointerDown={(event) => {
        // A press on the dimmed page (not in the dialog) closes it, as the close button does.
        if (event.target === event.currentTarget && !busy) close();
      }}
    >
      <div
        className="za-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${id}-t`}
        ref={box}
        tabIndex={-1}
      >
        <div className="za-dialog-head">
          <h2 id={`${id}-t`}>
            <QrCode aria-hidden="true" />
            {t('channels.zalo.dialog.title')}
          </h2>
          <button
            type="button"
            className="icon-btn"
            onClick={close}
            disabled={busy}
            aria-label={t('channels.zalo.dialog.close')}
          >
            <X aria-hidden="true" />
          </button>
        </div>
        <div className="za-dialog-body">
          {children}
        </div>
        <div className="za-dialog-foot">
          {foot}
        </div>
      </div>
    </div>,
    document.body,
  );
}
