// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Kết nối Claude" on the Claude Code card (EVE-100 part (c), round 14 B1, as in ma_nguon-mau):
// Eve One runs `claude setup-token` on its own server, this box shows the claude.ai sign-in link
// it prints, and the owner pastes back the code the sign-in page shows. The token goes straight
// into the encrypted store on the server and is never shown here. "Lấy token mới" on an account
// does the same and replaces that account's token. Written for Eve, no code copied.
// M12 D2-17: with ``step="login"`` the same box runs step 1, the full claude.ai sign-in
// (`claude auth login`): the session is saved on the server and the account comes back to the
// caller (``onSaved``), which then runs step 2 (the backup token) for it.
import { ExternalLink, KeyRound, Plug } from 'lucide-react';
import { type FormEvent, useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { formatDate } from '../../ui/datetime';
import { useKept, useKeptAnswer, useKeptNote } from '../../ui/useKept';
import {
  loginState,
  type ModelsAccount,
  type ModelsCard,
  sendLoginCode,
  sendSigninCode,
  signinState,
  startLogin,
  startSignin,
  stopLogin,
  stopSignin,
} from './api';
import type { CardActions } from './CardPanel';
import { modelsError } from './common';

/** The server ends a sign-in after 15 minutes; the box looks every 10 seconds meanwhile. */
const LOOK_MS = 10_000;
/** Reasons after which the server has stopped the command: a new link is the retry. */
const OVER = new Set(['refused', 'timeout', 'ended', 'no_session', 'no_link', 'not_saved']);

/** The calls of each step: step 1 the claude.ai session, step 2 (and "token only") the token. */
const CALLS = {
  token: { start: startSignin, code: sendSigninCode, look: signinState, stop: stopSignin },
  login: { start: startLogin, code: sendLoginCode, look: loginState, stop: stopLogin },
};

interface Props {
  card: ModelsCard;
  run: CardActions['run'];
  /** The account whose token is replaced ("Lấy token mới"); none adds an account. */
  account?: ModelsAccount;
  /** Show a name field for a new account (as in ma_nguon-mau's "Thêm tài khoản"). */
  askLabel?: boolean;
  /** Start at once (the account menu was the click). */
  autoStart?: boolean;
  onDone: () => void;
  onCancel?: () => void;
  /** ``login``: step 1, the claude.ai session; ``token`` (default): the long-lived token. */
  step?: 'login' | 'token';
  /** Step 1: the saved account goes here instead of reloading the page (step 2 follows). */
  onSaved?: (account: ModelsAccount) => void;
  /** Called when the sign-in fails, so the caller can offer another way. */
  onFailed?: () => void;
}

export function ClaudeSignIn({
  card,
  run,
  account,
  askLabel = false,
  autoStart = false,
  onDone,
  onCancel,
  step = 'token',
  onSaved,
  onFailed,
}: Props) {
  const { t } = useTranslation();
  const calls = CALLS[step];
  // Turning the phone keeps the sign-in that is under way, with its link.
  const kept = `models.${card.id}.${account?.id ?? 'new'}.${step}`;
  const [link, setLink] = useKeptAnswer(`${kept}.link`, '');
  // The id of this box's sign-in: every look, code and cancel names it, so another tab or
  // account row never acts on it (security review of part (c)).
  const [session, setSession] = useKept(`${kept}.session`, '');
  const [code, setCode] = useKept(`${kept}.code`, '');
  const [label, setLabel] = useKept(`${kept}.label`, '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote(`${kept}.error`, '');
  const started = useRef(session !== '');

  const start = useCallback(async () => {
    setBusy(true);
    setError('');
    try {
      const now = await calls.start(card.id, account ? { account: account.id } : { label: label.trim() });
      setSession(now.run);
      setLink(now.link);
      setCode('');
    } catch (err) {
      setError(modelsError(err, t));
      onFailed?.();
    } finally {
      setBusy(false);
    }
  }, [account, calls, card.id, label, onFailed, setCode, setLink, setSession, t, setError]);

  useEffect(() => {
    if (!autoStart || started.current) return;
    started.current = true;
    const timer = window.setTimeout(() => void start(), 0);
    return () => window.clearTimeout(timer);
  }, [autoStart, start]);

  // A link left open runs out on the server: say so instead of taking a code that cannot work.
  useEffect(() => {
    if (!link || !session) return undefined;
    const timer = window.setInterval(() => {
      void calls
        .look(card.id, session)
        .then((now) => {
          if (now.state !== 'waiting') {
            setLink('');
            setSession('');
            setError(t('models.signin.failed.ended'));
          }
        })
        .catch(() => undefined);
    }, LOOK_MS);
    return () => window.clearInterval(timer);
  }, [calls, card.id, link, session, setLink, setSession, t, setError]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!code.trim()) return;
    setBusy(true);
    setError('');
    try {
      const saved = await calls.code(card.id, code, session);
      setLink('');
      setSession('');
      setCode('');
      if (onSaved) {
        onSaved(saved);
        return;
      }
      const day = saved.expires_at ? formatDate(saved.expires_at) : '';
      // The page reloads and says it in the shared line under the tabs.
      await run(async () => saved, t('models.signin.done', { name: card.label, date: day }));
      onDone();
    } catch (err) {
      setError(modelsError(err, t));
      if (err instanceof ApiError && OVER.has(String(err.details.reason))) {
        setLink('');
        setSession('');
        onFailed?.();
      }
    } finally {
      setBusy(false);
    }
  }

  function cancel() {
    if (session) void calls.stop(card.id, session).catch(() => undefined);
    setSession('');
    setLink('');
    setCode('');
    setError('');
    onCancel?.();
  }

  return (
    <div className="md-signin">
      {!link && askLabel && !account && (
        <label className="md-field">
          <span>{t('models.account.nameLabel')}</span>
          <input maxLength={40} placeholder={t('models.account.namePlaceholder')} value={label} onChange={(e) => setLabel(e.target.value)} />
        </label>
      )}
      {!link ? (
        <div className="md-row-actions">
          <button type="button" disabled={busy} onClick={() => void start()}>
            <Plug aria-hidden="true" />
            {busy
              ? t('models.signin.starting')
              : step === 'login'
                ? account
                  ? t('models.login.change')
                  : t('models.login.start')
                : account
                  ? account.has_key
                    ? t('models.signin.renew')
                    : t('models.login.getBackup')
                  : t('models.claudeCode.connect')}
          </button>
          {onCancel && (
            <button type="button" className="secondary" disabled={busy} onClick={cancel}>
              {t('models.cancel')}
            </button>
          )}
        </div>
      ) : (
        <form className="md-signin-steps" onSubmit={(e) => void submit(e)}>
          <ol>
            <li>
              <div className="md-signin-step">
                <a className="secondary" href={link} target="_blank" rel="noopener noreferrer">
                  <ExternalLink aria-hidden="true" />
                  {t('models.signin.open')}
                </a>
                <span className="muted small">{t('models.signin.openHelp')}</span>
              </div>
            </li>
            <li>
              <label className="md-field">
                <span>{t('models.signin.codeLabel')}</span>
                <input
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  autoComplete="off"
                  spellCheck={false}
                  maxLength={2048}
                  data-1p-ignore=""
                  data-lpignore="true"
                />
              </label>
            </li>
          </ol>
          <div className="md-row-actions">
            <button type="submit" disabled={busy || !code.trim()}>
              <KeyRound aria-hidden="true" />
              {busy ? t('models.signin.saving') : step === 'login' ? t('models.login.save') : t('models.signin.save')}
            </button>
            <button type="button" className="secondary" disabled={busy} onClick={cancel}>
              {t('models.cancel')}
            </button>
          </div>
          <p className="muted small">{step === 'login' ? t('models.login.expiry') : t('models.signin.expiry')}</p>
        </form>
      )}
      {error && (
        <p className="error small" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
