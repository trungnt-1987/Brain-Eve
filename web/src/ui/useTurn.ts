// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Answers that come back in another order than they were asked for: open A (slow), then B, and A's
// answer must not replace B on screen. Take a turn before asking; use the answer only while the
// turn is still the newest one.
import { useCallback, useRef } from 'react';

/** ``const mine = take();`` before the request, ``if (mine()) show(answer)`` after it. */
export function useTurn(): () => () => boolean {
  const newest = useRef(0);
  return useCallback(() => {
    const turn = (newest.current += 1);
    return () => turn === newest.current;
  }, []);
}
