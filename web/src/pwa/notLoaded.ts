// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// A file of this page (the code of a screen, the words of a language) could not be fetched. A newer
// Eve on the server no longer has this page's files: the page reloads (DEV4-11, RQA1-02); anything
// else is a lost connection.
import { useEffect, useState } from 'react';

import { runningBuild, serverBuild } from './version';

const RELOADED_KEY = 'eve.screen.reloaded';
/** A second automatic reload of the same screen within this time is left to the user. */
const RELOAD_GAP_MS = 60_000;

/** Whether this screen may reload itself now: once per screen and minute, so a file that is
 *  really gone (not just out of reach) never makes the page reload in a loop. */
export function mayReload(path: string): boolean {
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

/** Why the file did not come; ``updated``: the page reloads in a moment. */
export function useNotLoaded(): 'asking' | 'updated' | 'offline' {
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
  return why;
}
