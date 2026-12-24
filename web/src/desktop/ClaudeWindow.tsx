// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Claude Code signs in in a window of its own: Eve opens it, waits, and never sees the password.
// Eve fetches Claude Code from its maker first; until it is there this place says how far it is.
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../api';
import { claudeState, fetchClaudeCode, getClaudeCode, startClaude, stopClaude, type ClaudeCode } from './bridge';
import './desktop.css';
import './i18n';

const POLL_MS = 2000;
/** The sign-in that is open: another screen may be looked at while it waits. */
let open: string | null = null;

interface Props {
  /** Said next to the button until there is something newer. */
  help?: string;
  onDone: () => void;
  onWaiting?: (waiting: boolean) => void;
}

export function ClaudeWindow(props: Props) {
  const { code, ready, setCode } = useClaudeCode();
  if (code === undefined) return null;
  return ready ? <SignIn {...props} /> : code && <Fetching code={code} onChange={setCode} />;
}

/** On a card that is signed in already: only while Claude Code itself is missing. */
export function ClaudeMissing() {
  const { code, ready, setCode } = useClaudeCode();
  return !code || ready ? null : <Fetching code={code} onChange={setCode} />;
}

function useClaudeCode() {
  /** Undefined: not known yet. Null: it came with this Eve. */
  const [code, setCode] = useState<ClaudeCode | null>();
  const ready = code === null || code?.phase === 'ready';

  useEffect(() => {
    if (ready) return undefined;
    const look = () =>
      getClaudeCode().then(setCode, (err: unknown) => {
        if (err instanceof ApiError && err.status === 404) setCode(null);
      });
    void look();
    const timer = window.setInterval(() => void look(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [ready]);

  return { code, ready, setCode };
}

function Fetching({ code, onChange }: { code: ClaudeCode; onChange: (next: ClaudeCode) => void }) {
  const { t } = useTranslation();
  const [failed, setFailed] = useState(false);
  const line = useRef<HTMLParagraphElement>(null);
  const { phase, size_mb: size, done_mb: done } = code;
  const stopped = phase === 'absent' || phase === 'failed';
  const share = phase === 'unpacking' ? 100 : Math.min(100, Math.round((done / Math.max(1, size)) * 100));
  const text =
    phase === 'failed' && code.problem ? t(`desktop.claudeCode.problem.${code.problem}`) : t(`desktop.claudeCode.${phase}`, { done, size });

  async function ask() {
    setFailed(false);
    try {
      onChange(await fetchClaudeCode());
      line.current?.focus(); // the button is gone now
    } catch {
      setFailed(true);
    }
  }

  return (
    <div className="dk-way-form">
      <p ref={line} tabIndex={-1} className="grow" role={phase === 'failed' || failed ? 'alert' : undefined}>
        {failed ? t('desktop.error') : text}
      </p>
      {stopped ? (
        <button type="button" className="secondary" onClick={() => void ask()}>
          {t(phase === 'failed' ? 'desktop.claudeCode.again' : 'desktop.claudeCode.fetch')}
        </button>
      ) : (
        <span className="dk-meter" role="progressbar" aria-label={t('desktop.claudeCode.bar')} aria-valuemin={0} aria-valuemax={100} aria-valuenow={share}>
          <i style={{ width: `${share}%` }} />
        </span>
      )}
    </div>
  );
}

function SignIn({ help = '', onDone, onWaiting }: Props) {
  const { t } = useTranslation();
  const [run, keepRun] = useState(open);
  const [said, setSaid] = useState('');

  useEffect(() => onWaiting?.(run !== null), [run, onWaiting]);

  useEffect(() => {
    if (run === null) return undefined;
    const timer = window.setInterval(() => {
      claudeState(run).then(
        (now) => {
          if (now.state === 'waiting') return;
          setRun(null);
          if (now.state === 'done') onDone();
          else setSaid(t('desktop.first.claudeEnded'));
        },
        (err: unknown) => {
          // Eve started again meanwhile: it knows nothing of that window any more.
          if (err instanceof ApiError && err.status === 404) setRun(null);
        },
      );
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [run, onDone, t]);

  function setRun(next: string | null) {
    open = next;
    keepRun(next);
  }

  async function start() {
    setSaid('');
    try {
      setRun((await startClaude()).run);
    } catch {
      setSaid(t('desktop.first.connectFailed'));
    }
  }

  return (
    <div className="dk-way-form">
      <p className="grow" role="status">
        {run === null ? said || help : t('desktop.first.claudeWait')}
      </p>
      {run === null ? (
        <button type="button" className="secondary" onClick={() => void start()}>
          {t('desktop.first.claudeOpen')}
        </button>
      ) : (
        <button
          type="button"
          className="secondary"
          onClick={() => {
            void stopClaude(run).catch(() => undefined);
            setRun(null);
          }}
        >
          {t('desktop.first.claudeStop')}
        </button>
      )}
    </div>
  );
}
