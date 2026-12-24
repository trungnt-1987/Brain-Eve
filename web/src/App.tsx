// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Top level: loading, the sign-in page, the lock screen, or the app. A locked session shows
// only the lock screen; the app is unmounted until it opens again (M9 PR2). While the server
// cannot be reached at start, a waiting message instead of the sign-in page (M9 PR10).
// The connection and new-version bands sit above all of them.
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { BrowserRouter } from 'react-router';

import { getSession, lockSession, logout, onAuthEvent, type SessionInfo } from './api';
import { LockScreen } from './auth/LockScreen';
import { BrainsProvider } from './brains/BrainsContext';
import { listenSession, postSession } from './auth/sessionChannel';
import { SignInGate } from './auth/setup/SignInGate';
import { setTwoFactorOn } from './auth/twoFactor';
import { isReachable, useReachable } from './pwa/connection';
import { PwaBands } from './pwa/PwaBands';
import { AppShell } from './shell/AppShell';
import { forgetCachedPalette } from './ui/display';
import { forgetBrainData } from './notes/drafts';

type State =
  | { kind: 'loading' }
  | { kind: 'unreachable' }
  | { kind: 'anonymous'; notice: string | null }
  | { kind: 'signed-in'; session: SessionInfo };

export function App() {
  return (
    <>
      <PwaBands />
      <Screens />
    </>
  );
}

function Screens() {
  const { t } = useTranslation();
  const [state, setState] = useState<State>({ kind: 'loading' });
  const reachable = useReachable();
  const twoFactor = state.kind === 'signed-in' ? state.session.two_factor : undefined;
  useEffect(() => setTwoFactorOn(twoFactor), [twoFactor]);

  const markLocked = useCallback(() => {
    setState((s) => (s.kind === 'signed-in' && !s.session.locked ? { ...s, session: { ...s.session, locked: true } } : s));
  }, []);

  const signedOut = useCallback((notice: string | null = null) => {
    setState({ kind: 'anonymous', notice });
  }, []);

  /** The session ran out or was ended by itself: what was typed goes, a meeting goes on being recorded and the
   * sign-in page says so. */
  const sessionEnded = useCallback(
    (notice: string | null = null) => {
      window.dispatchEvent(new Event('eve:session-ended'));
      signedOut(notice);
    },
    [signedOut],
  );

  // Sound of old recordings that nobody came back for does not stay in the browser: loading this removes it.
  useEffect(() => {
    void import('./features/meetings/live').catch(() => undefined);
  }, []);

  /** Ask the server where the session stands (another tab may have changed it). */
  const reload = useCallback(() => {
    getSession()
      .then((session) => (session ? setState({ kind: 'signed-in', session }) : sessionEnded()))
      .catch(() => undefined);
  }, [sessionEnded]);

  useEffect(() => {
    let active = true;
    getSession()
      .then((session) => {
        if (active) setState(session ? { kind: 'signed-in', session } : { kind: 'anonymous', notice: null });
      })
      .catch(() => {
        // No answer from the server is not "signed out": wait for it instead (round 12 P2).
        if (active) setState(isReachable() ? { kind: 'anonymous', notice: null } : { kind: 'unreachable' });
      });
    return () => {
      active = false;
    };
  }, []);

  // The server answers again: ask where the session stands.
  useEffect(() => {
    if (state.kind !== 'unreachable' || !reachable) return;
    getSession()
      .then((session) => setState(session ? { kind: 'signed-in', session } : { kind: 'anonymous', notice: null }))
      .catch(() => {
        if (isReachable()) setState({ kind: 'anonymous', notice: null });
      });
  }, [state.kind, reachable]);

  // Any request that finds the session locked or ended, and messages from other tabs.
  useEffect(() => {
    const stopApi = onAuthEvent((event) => {
      if (event === 'locked') markLocked();
      else {
        sessionEnded(t('login.ended'));
      }
    });
    const stopTabs = listenSession((message) => {
      if (message.type === 'locked') markLocked();
      else if (message.type === 'unlocked') reload();
      else if (message.type === 'signed-out') {
        window.dispatchEvent(new Event('eve:sign-out'));
        signedOut();
      }
    });
    return () => {
      stopApi();
      stopTabs();
    };
  }, [markLocked, signedOut, sessionEnded, reload, t]);

  async function lock() {
    markLocked();
    postSession({ type: 'locked' });
    try {
      await lockSession();
    } catch {
      // the lock screen asks the server again when it unlocks
    }
  }

  async function signOut() {
    // A meeting being recorded lets go of the microphone (features/meetings/live.ts).
    window.dispatchEvent(new Event('eve:sign-out'));
    try {
      await logout();
    } finally {
      forgetCachedPalette();
      forgetBrainData();
      postSession({ type: 'signed-out' });
      signedOut();
    }
  }

  if (state.kind === 'signed-in' && state.session.locked) {
    return (
      <LockScreen
        session={state.session}
        onUnlocked={(session) => {
          setState({ kind: 'signed-in', session });
          postSession({ type: 'unlocked' });
        }}
        onEnded={sessionEnded}
        onSignOut={signOut}
      />
    );
  }

  if (state.kind === 'signed-in') {
    // Pages live under /b/<Brain id>/ (ADR 0012); links inside the app stay "/chat", ...
    return (
      <BrainsProvider>
        {(brainId) => (
          <BrowserRouter basename={`/b/${brainId}`}>
            <AppShell
              session={state.session}
              onSignOut={signOut}
              onLock={lock}
              onSessionChange={(session) => setState({ kind: 'signed-in', session })}
            />
          </BrowserRouter>
        )}
      </BrainsProvider>
    );
  }

  if (state.kind === 'unreachable') {
    return (
      <p className="pwa-unreachable" role="status">
        {t('pwa.unreachable')}
      </p>
    );
  }

  if (state.kind === 'loading') {
    return (
      <p className="auth-loading" role="status">
        {t('common.loading')}
      </p>
    );
  }

  return (
    <SignInGate
      notice={state.notice}
      onSignedIn={(session) => {
        setState({ kind: 'signed-in', session });
        postSession({ type: 'unlocked' });
      }}
    />
  );
}
