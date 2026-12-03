// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Đăng nhập ChatGPT" on the ChatGPT card (M12 D2-11, as in ma_nguon-mau): Eve One asks OpenAI
// for a short code, the owner opens auth.openai.com/codex/device and types it, and the server
// saves the account once OpenAI says the code was typed. The box only ever shows the code and the
// link; tokens never reach the browser. "Đăng nhập lại" on an account replaces its sign-in.
// Not an official way in: the card says so. Written for Eve, no code copied.
import { Check, Copy, ExternalLink, LogIn } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { type ModelsAccount, type ModelsCard, signinState, startSignin, stopSignin } from './api';
import type { CardActions } from './CardPanel';
import { modelsError } from './common';

/** How often the box asks the server (the server asks OpenAI at most once per its interval). */
const LOOK_MS = 5_000;
/** The only page the code is typed on; any other link from the server is never shown. */
const VERIFY = 'https://auth.openai.com/codex/device';

interface Props {
  card: ModelsCard;
  run: CardActions['run'];
  /** The account signed in again; none adds an account. */
  account?: ModelsAccount;
  /** Show a name field for a new account. */
  askLabel?: boolean;
  autoStart?: boolean;
  onDone: () => void;
  onCancel?: () => void;
}

export function ChatGPTSignIn({ card, run, account, askLabel = false, autoStart = false, onDone, onCancel }: Props) {
  const { t } = useTranslation();
  const [session, setSession] = useState('');
  const [code, setCode] = useState('');
  const [label, setLabel] = useState('');
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState('');
  const started = useRef(false);

  const start = useCallback(async () => {
    setBusy(true);
    setError('');
    try {
      const now = await startSignin(card.id, account ? { account: account.id } : { label: label.trim() });
      setSession(now.run);
      setCode(now.user_code ?? '');
      setCopied(false);
    } catch (err) {
      setError(modelsError(err, t));
    } finally {
      setBusy(false);
    }
  }, [account, card.id, label, t]);

  useEffect(() => {
    if (!autoStart || started.current) return;
    started.current = true;
    const timer = window.setTimeout(() => void start(), 0);
    return () => window.clearTimeout(timer);
  }, [autoStart, start]);

  // Ask every few seconds whether the code was typed; the server saves the account itself.
  useEffect(() => {
    if (!session) return undefined;
    let stopped = false;
    const timer = window.setInterval(() => {
      void signinState(card.id, session)
        .then(async (now) => {
          if (stopped) return;
          if (now.state === 'done') {
            stopped = true;
            setSession('');
            setCode('');
            await run(async () => now, t('models.chatgpt.done', { name: card.label }));
            onDone();
          } else if (now.state !== 'waiting') {
            stopped = true;
            setSession('');
            setCode('');
            setError(t(`models.chatgpt.failed.${now.reason || 'ended'}`, { defaultValue: t('models.chatgpt.failed.ended') }));
          }
        })
        .catch(() => undefined);
    }, LOOK_MS);
    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
  }, [card.id, card.label, onDone, run, session, t]);

  function cancel() {
    if (session) void stopSignin(card.id, session).catch(() => undefined);
    setSession('');
    setCode('');
    setError('');
    onCancel?.();
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="md-signin">
      {!session && askLabel && !account && (
        <label className="md-field">
          <span>{t('models.account.nameLabel')}</span>
          <input maxLength={40} placeholder={t('models.account.namePlaceholder')} value={label} onChange={(e) => setLabel(e.target.value)} />
        </label>
      )}
      {!session ? (
        <div className="md-row-actions">
          <button type="button" className="btn-primary" disabled={busy} onClick={() => void start()}>
            <LogIn aria-hidden="true" />
            {busy ? t('models.chatgpt.starting') : account ? t('models.chatgpt.again') : t('models.chatgpt.start')}
          </button>
          {onCancel && (
            <button type="button" className="btn-soft" disabled={busy} onClick={cancel}>
              {t('models.cancel')}
            </button>
          )}
        </div>
      ) : (
        <div className="md-signin-steps">
          <ol>
            <li>
              <div className="md-signin-step">
                <span>{t('models.chatgpt.step1')}</span>
                <a className="btn-soft" href={VERIFY} target="_blank" rel="noopener noreferrer">
                  <ExternalLink aria-hidden="true" />
                  {t('models.chatgpt.open')}
                </a>
              </div>
            </li>
            <li>
              <div className="md-signin-step">
                <span>{t('models.chatgpt.step2')}</span>
                <code className="md-user-code" aria-label={t('models.chatgpt.step2')}>
                  {code}
                </code>
                <button type="button" className="btn-soft" onClick={() => void copy()}>
                  {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
                  {copied ? t('models.chatgpt.copied') : t('models.chatgpt.copy')}
                </button>
              </div>
            </li>
          </ol>
          <p className="muted small" role="status">
            {t('models.chatgpt.waiting')}
          </p>
          <div className="md-row-actions">
            <button type="button" className="btn-soft" onClick={cancel}>
              {t('models.cancel')}
            </button>
          </div>
        </div>
      )}
      {error && (
        <p className="error small" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
