// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Đăng nhập ChatGPT" on the ChatGPT card (M12 D2-11, as in ma_nguon-mau): Eve One asks OpenAI
// for a short code, the owner opens auth.openai.com/codex/device and types it, and the server
// saves the account once OpenAI says the code was typed. The box only ever shows the code and the
// link; tokens never reach the browser. "Đăng nhập lại" on an account replaces its sign-in.
// M12 D2-39 (as in ma_nguon-mau 0.692): a second way, "Qua trình duyệt": the owner signs in on
// OpenAI's own page, the browser ends on localhost:1455/auth/callback?code=… (which does not
// open), and the owner pastes that address here once; the server checks it and saves the account.
// Not yet an official way in: the card says so. Written for Eve, no code copied.
import { Check, Copy, ExternalLink, LogIn } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { useKept, useKeptAnswer, useKeptNote } from '../../ui/useKept';
import { type ModelsAccount, type ModelsCard, sendSigninCallback, signinState, startBrowserSignin, startSignin, stopSignin } from './api';
import type { CardActions } from './CardPanel';
import { modelsError } from './common';

/** How often the box asks the server (the server asks OpenAI at most once per its interval). */
const LOOK_MS = 5_000;
/** The only page the code is typed on; any other link from the server is never shown. */
const VERIFY = 'https://auth.openai.com/codex/device';
/** The browser way's link must be OpenAI's own sign-in page; any other link is never shown. */
const AUTHORIZE = 'https://auth.openai.com/oauth/authorize?';

type Way = 'device' | 'browser';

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
  // Turning the phone keeps the sign-in that is under way, with its code or its link.
  const kept = `models.${card.id}.${account?.id ?? 'new'}.signin`;
  const [session, setSession] = useKept(`${kept}.session`, '');
  const [code, setCode] = useKept(`${kept}.code`, '');
  const [label, setLabel] = useKept(`${kept}.label`, '');
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useKeptNote(`${kept}.error`, '');
  const [way, setWay] = useKept<Way>(`${kept}.way`, 'device');
  /** The browser way: OpenAI's sign-in page, and the address pasted back. */
  const [link, setLink] = useKeptAnswer(`${kept}.link`, '');
  const [pasted, setPasted] = useKept(`${kept}.pasted`, '');
  const started = useRef(session !== '');

  const start = useCallback(async () => {
    setBusy(true);
    setError('');
    try {
      const body = account ? { account: account.id } : { label: label.trim() };
      if (way === 'browser') {
        const now = await startBrowserSignin(card.id, body);
        if (!now.link.startsWith(AUTHORIZE)) {
          void stopSignin(card.id, now.run).catch(() => undefined);
          setError(t('models.chatgpt.failed.refused'));
          return;
        }
        setLink(now.link);
        setPasted('');
        setSession(now.run);
      } else {
        const now = await startSignin(card.id, body);
        setSession(now.run);
        setCode(now.user_code ?? '');
        setCopied(false);
      }
    } catch (err) {
      setError(modelsError(err, t));
    } finally {
      setBusy(false);
    }
  }, [account, card.id, label, setCode, setLink, setPasted, setSession, t, way, setError]);

  function clear() {
    setSession('');
    setCode('');
    setLink('');
    setPasted('');
  }

  async function finish() {
    const address = pasted.trim();
    if (!address || !session || busy) return;
    setBusy(true);
    setError('');
    try {
      const now = await sendSigninCallback(card.id, address, session);
      clear();
      if (now.state === 'done') {
        await run(async () => now, t('models.chatgpt.done', { name: card.label }));
        onDone();
      } else {
        setError(t(`models.chatgpt.failed.${now.reason || 'ended'}`, { defaultValue: t('models.chatgpt.failed.ended') }));
      }
    } catch (err) {
      // A wrong paste keeps the sign-in waiting (the owner pastes again); anything else ends it.
      if (!(err instanceof ApiError && err.details.reason === 'paste')) clear();
      setError(modelsError(err, t));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    if (!autoStart || started.current) return;
    started.current = true;
    const timer = window.setTimeout(() => void start(), 0);
    return () => window.clearTimeout(timer);
  }, [autoStart, start]);

  // Ask every few seconds whether the code was typed; the server saves the account itself.
  useEffect(() => {
    if (!session || link) return undefined;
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
  }, [card.id, card.label, link, onDone, run, session, setCode, setSession, t, setError]);

  function cancel() {
    if (session) void stopSignin(card.id, session).catch(() => undefined);
    clear();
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
      {!session && (
        <fieldset className="md-way">
          <legend>{t('models.chatgpt.wayLabel')}</legend>
          {(['device', 'browser'] as const).map((w) => (
            <label key={w} className="md-way-option">
              <input type="radio" name={`chatgpt-way-${card.id}`} value={w} checked={way === w} disabled={busy} onChange={() => setWay(w)} />
              <span>
                <strong>{t(w === 'device' ? 'models.chatgpt.wayDevice' : 'models.chatgpt.wayBrowser')}</strong>
                <span className="muted small">{t(w === 'device' ? 'models.chatgpt.wayDeviceHelp' : 'models.chatgpt.wayBrowserHelp')}</span>
              </span>
            </label>
          ))}
        </fieldset>
      )}
      {!session ? (
        <div className="md-row-actions">
          <button type="button" disabled={busy} onClick={() => void start()}>
            <LogIn aria-hidden="true" />
            {busy ? t('models.chatgpt.starting') : account ? t('models.chatgpt.again') : t('models.chatgpt.start')}
          </button>
          {onCancel && (
            <button type="button" className="secondary" disabled={busy} onClick={cancel}>
              {t('models.cancel')}
            </button>
          )}
        </div>
      ) : link ? (
        <div className="md-signin-steps">
          <ol>
            <li>
              <div className="md-signin-step">
                <span>{t('models.chatgpt.browserStep1')}</span>
                <a className="secondary" href={link} target="_blank" rel="noopener noreferrer">
                  <ExternalLink aria-hidden="true" />
                  {t('models.chatgpt.browserOpen')}
                </a>
              </div>
            </li>
            <li>
              <div className="md-signin-step">
                <span>{t('models.chatgpt.browserStep2')}</span>
                <label className="md-field md-paste">
                  <span>{t('models.chatgpt.pasteLabel')}</span>
                  <input
                    maxLength={4096}
                    autoComplete="off"
                    spellCheck={false}
                    placeholder={t('models.chatgpt.pastePlaceholder')}
                    value={pasted}
                    onChange={(e) => setPasted(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') void finish();
                    }}
                  />
                </label>
              </div>
            </li>
          </ol>
          <p className="muted small" role="status">
            {t('models.chatgpt.browserWaiting')}
          </p>
          <div className="md-row-actions">
            <button type="button" disabled={busy || !pasted.trim()} onClick={() => void finish()}>
              <Check aria-hidden="true" />
              {busy ? t('models.chatgpt.finishing') : t('models.chatgpt.finish')}
            </button>
            <button type="button" className="secondary" disabled={busy} onClick={cancel}>
              {t('models.cancel')}
            </button>
          </div>
        </div>
      ) : (
        <div className="md-signin-steps">
          <ol>
            <li>
              <div className="md-signin-step">
                <span>{t('models.chatgpt.step1')}</span>
                <a className="secondary" href={VERIFY} target="_blank" rel="noopener noreferrer">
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
                <button type="button" className="secondary" onClick={() => void copy()}>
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
            <button type="button" className="secondary" onClick={cancel}>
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
