// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Eve có bản mới · Tải lại" (round 12 P3). The build puts its id in <meta name="eve-build">
// and in /version.json (see vite.config.ts). An open page asks /version.json every 10 minutes
// while it is shown, when it is shown again and when the server answers again; a different id
// means the server was updated. The page never reloads by itself, so nothing being typed is
// lost.
import { useEffect, useState } from 'react';

import { useReachable } from './connection';

export const VERSION_CHECK_MS = 10 * 60_000;

/** The id of the build this page runs, or null in development and tests. */
export function runningBuild(): string | null {
  const meta = document.querySelector<HTMLMetaElement>('meta[name="eve-build"]');
  return meta?.content || null;
}

/** The id of the build the server has now, or null when it cannot be read. */
export async function serverBuild(): Promise<string | null> {
  try {
    const response = await fetch('/version.json', { cache: 'no-store', credentials: 'same-origin' });
    if (!response.ok) return null;
    const body: unknown = await response.json();
    const build = (body as { build?: unknown } | null)?.build;
    return typeof build === 'string' && /^[0-9a-f]{8,64}$/.test(build) ? build : null;
  } catch {
    return null;
  }
}

/** True once the server has a newer build than this page. */
export function useNewVersion(): boolean {
  const [newer, setNewer] = useState(false);
  const reachable = useReachable();

  useEffect(() => {
    const mine = runningBuild();
    if (!mine || newer || !reachable) return;
    let stopped = false;
    const check = () => {
      if (document.visibilityState !== 'visible') return;
      void serverBuild().then((theirs) => {
        if (!stopped && theirs && theirs !== mine) setNewer(true);
      });
    };
    const onShow = () => {
      if (document.visibilityState === 'visible') check();
    };
    check();
    const every = setInterval(check, VERSION_CHECK_MS);
    document.addEventListener('visibilitychange', onShow);
    return () => {
      stopped = true;
      clearInterval(every);
      document.removeEventListener('visibilitychange', onShow);
    };
  }, [newer, reachable]);

  return newer;
}
