// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// One screen that fails while drawing (for example a note with text the renderer did not
// expect) shows a short message instead of taking the whole app down; the menu stays usable
// and opening another screen clears it.
import { Component, type ErrorInfo, type ReactNode, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { runningBuild, serverBuild } from '../pwa/version';

interface Props {
  /** A new value (the screen's address) clears the error. */
  resetKey: string;
  children: ReactNode;
}

interface State {
  failedAt: string | null;
  /** The code of the screen could not be fetched (no connection), nothing is wrong with it. */
  offline: boolean;
}

// What browsers say when the file of a screen opened for the first time cannot be fetched.
// (The build's own loader reports the style sheet of the screen first: "Unable to preload CSS for …".)
const NOT_LOADED = /unable to preload|dynamically imported module|importing a module script failed|module script|failed to fetch|load failed|chunk/i;
const RELOADED_KEY = 'eve.screen.reloaded';
const PROBE_MS = 5000;
/** A second automatic reload of the same screen within this time is left to the user. */
const RELOAD_GAP_MS = 60_000;

/** Whether this screen may reload itself now: once per screen and minute, so a file that is
 *  really gone (not just out of reach) never makes the page reload in a loop. */
function mayReload(path: string): boolean {
  try {
    const [at, where] = (window.sessionStorage.getItem(RELOADED_KEY) ?? '').split('|');
    if (where === path && Date.now() - Number(at) < RELOAD_GAP_MS) return false;
    window.sessionStorage.setItem(RELOADED_KEY, `${Date.now()}|${path}`);
  } catch {
    /* no storage: reload anyway, the user asked for this screen */
  }
  return true;
}

/** Time to read "Eve was updated" before the page reloads. */
const UPDATED_MS = 1500;

/** The code of the screen did not come. A newer Eve on the server no longer has this page's files:
 *  say that and reload (DEV4-11); anything else is a lost connection. */
function ScreenNotLoaded() {
  const { t } = useTranslation();
  const [why, setWhy] = useState<'asking' | 'updated' | 'offline'>('asking');
  useEffect(() => {
    let stopped = false;
    let timer: number | undefined;
    const mine = runningBuild();
    void (mine ? serverBuild() : Promise.resolve(null)).then((theirs) => {
      if (stopped) return;
      if (theirs === null || theirs === mine) {
        setWhy('offline');
        return;
      }
      setWhy('updated');
      timer = window.setTimeout(() => {
        if (mayReload(window.location.pathname)) window.location.reload();
      }, UPDATED_MS);
    });
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, []);
  if (why === 'offline') return <ScreenOffline />;
  if (why === 'asking') {
    return (
      <p className="screen-loading" role="status">
        {t('common.loading')}
      </p>
    );
  }
  return (
    <div className="screen-error" role="alert">
      <p>{t('common.screenError.updated')}</p>
      <button type="button" className="secondary" onClick={() => window.location.reload()}>
        {t('common.screenError.reload')}
      </button>
    </div>
  );
}

/** The screen was opened without a connection: say so, and come back by itself once the server
 *  answers again (v0.1.28, QA7-019). */
function ScreenOffline() {
  const { t } = useTranslation();
  useEffect(() => {
    let stopped = false;
    const probe = () => {
      void fetch('/api/health', { cache: 'no-store' })
        .then((r) => {
          if (r.ok && !stopped && mayReload(window.location.pathname)) window.location.reload();
        })
        .catch(() => undefined);
    };
    const timer = window.setInterval(probe, PROBE_MS);
    window.addEventListener('online', probe);
    return () => {
      stopped = true;
      window.clearInterval(timer);
      window.removeEventListener('online', probe);
    };
  }, []);
  return (
    <div className="screen-error" role="alert">
      <p>{t('common.screenError.offline')}</p>
      <button type="button" className="secondary" onClick={() => window.location.reload()}>
        {t('common.screenError.retry')}
      </button>
    </div>
  );
}

function ScreenError() {
  const { t } = useTranslation();
  return (
    <div className="screen-error" role="alert">
      <p>{t('common.screenError.body')}</p>
      <button type="button" className="secondary" onClick={() => window.location.reload()}>
        {t('common.screenError.reload')}
      </button>
    </div>
  );
}

export class ScreenBoundary extends Component<Props, State> {
  state: State = { failedAt: null, offline: false };

  static getDerivedStateFromError(error: unknown): Partial<State> {
    const text = error instanceof Error ? `${error.name} ${error.message}` : String(error);
    return { failedAt: '', offline: NOT_LOADED.test(text) };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    // Kept in the browser console for a bug report; nothing is sent anywhere.
    console.error('Screen failed to render', error, info.componentStack);
    this.setState({ failedAt: this.props.resetKey });
  }

  render() {
    const { failedAt } = this.state;
    if (failedAt !== null && (failedAt === '' || failedAt === this.props.resetKey)) {
      return this.state.offline ? <ScreenNotLoaded /> : <ScreenError />;
    }
    return this.props.children;
  }
}
