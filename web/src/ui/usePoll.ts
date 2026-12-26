// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The one way a screen asks the server again and again. A tab nobody looks at asks nothing; shown
// again, it asks at once and goes on from there.
import { useEffect } from 'react';
import { isShown } from './seen';

interface Options {
  /** False when the screen reads the first time by itself. */
  now?: boolean;
  /** Another value asks at once and starts the pause anew. */
  again?: unknown;
}

/**
 * Call ``work`` now and then ``ms`` after each time it ended, while mounted; ``ms`` null: not now.
 * ``background`` tells the timed calls (they do not count as the owner being active) from the first.
 */
export function usePoll(work: (background: boolean) => Promise<unknown>, ms: number | null, { now = true, again }: Options = {}): void {
  useEffect(() => {
    if (ms === null) return undefined;
    let timer = 0;
    let running = false;
    let over = false;
    const wait = () => {
      window.clearTimeout(timer);
      if (!over && !running && isShown()) timer = window.setTimeout(() => run(true), ms);
    };
    const run = (background: boolean) => {
      running = true;
      const done = () => {
        running = false;
        wait();
      };
      work(background).then(done, done);
    };
    const turned = () => {
      window.clearTimeout(timer);
      if (isShown() && !running) run(true);
    };
    if (now) run(false);
    else wait();
    document.addEventListener('visibilitychange', turned);
    return () => {
      over = true;
      window.clearTimeout(timer);
      document.removeEventListener('visibilitychange', turned);
    };
  }, [work, ms, now, again]);
}
