// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Eve có bản cập nhật mới · Tải lại" (round 12 P3). The build puts its id in
// <meta name="eve-build"> and in /version.json (see vite.config.ts). An open page asks
// /version.json at 3h every day on this device's clock (owner, 28/11: C1, then round 13 U3, one
// time for this and the server's check for new releases), makes up a missed
// check when it is shown again after more than 24 hours, and asks when it opens and when the
// server answers again after an outage (it may just have been updated, and the page may come
// from the kept frame). A different id means the server was updated. The page never reloads by
// itself, so nothing being typed is lost.
import { useEffect, useState } from 'react';

import { useReachable } from './connection';

/** A page left open asks at least this often. */
export const VERSION_CHECK_MS = 24 * 60 * 60_000;

/** The hour of the daily check, on this device's clock. */
export const CHECK_HOUR = 3;

/** Milliseconds from `now` to the next CHECK_HOUR o'clock on this device's clock. */
export function untilCheckHour(now = new Date()): number {
  const next = new Date(now);
  next.setHours(CHECK_HOUR, 0, 0, 0);
  if (next.getTime() <= now.getTime()) next.setDate(next.getDate() + 1);
  return next.getTime() - now.getTime();
}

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
    let due = false;
    let last = 0;
    let daily: ReturnType<typeof setTimeout> | undefined;
    const check = () => {
      // A hidden tab asks when it is shown again.
      if (document.visibilityState !== 'visible') {
        due = true;
        return;
      }
      due = false;
      last = Date.now();
      void serverBuild().then((theirs) => {
        if (!stopped && theirs && theirs !== mine) setNewer(true);
      });
    };
    const everyDay = () => {
      daily = setTimeout(() => {
        check();
        everyDay();
      }, untilCheckHour());
    };
    const onShow = () => {
      if (document.visibilityState === 'visible' && (due || Date.now() - last >= VERSION_CHECK_MS)) check();
    };
    check();
    everyDay();
    document.addEventListener('visibilitychange', onShow);
    return () => {
      stopped = true;
      clearTimeout(daily);
      document.removeEventListener('visibilitychange', onShow);
    };
  }, [newer, reachable]);

  return newer;
}
