// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Claude Code signs in in a window of its own: Eve opens it, waits, and never sees the password.
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { claudeState, startClaude, stopClaude } from './bridge';
import './desktop.css';
import './i18n';

const POLL_MS = 2000;

interface Props {
  /** Said next to the button until there is something newer. */
  help?: string;
  onDone: () => void;
  onWaiting?: (waiting: boolean) => void;
}

export function ClaudeWindow({ help = '', onDone, onWaiting }: Props) {
  const { t } = useTranslation();
  const [run, setRun] = useState<string | null>(null);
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
        () => undefined,
      );
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [run, onDone, t]);

  async function open() {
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
        <button type="button" className="secondary" onClick={() => void open()}>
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
