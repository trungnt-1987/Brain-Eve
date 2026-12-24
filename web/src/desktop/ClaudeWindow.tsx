// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Claude Code signs in in a window of its own: Eve opens it, waits, and never sees the password.
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../api';
import { claudeState, startClaude, stopClaude } from './bridge';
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

export function ClaudeWindow({ help = '', onDone, onWaiting }: Props) {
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
