// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// useState for what a person is typing in a form that both layouts draw (v0.1.29). Turning a phone on
// its side changes the layout, which draws the form anew: with a key of its own the text goes with it.
// Closing the form or leaving the screen forgets it. Memory only, nothing is written to the browser.
import { type Dispatch, type SetStateAction, useCallback, useEffect, useState } from 'react';

import { isPhone } from './usePhone';

interface Entry {
  value: unknown;
  /** Who shows it now; null after a change of layout, until the form is drawn again. */
  owner: symbol | null;
}

const kept = new Map<string, Entry>();

export function useKept<T>(key: string, initial: T | (() => T)): [T, Dispatch<SetStateAction<T>>] {
  const [me] = useState(() => Symbol(key));
  const [layout] = useState(isPhone);
  const start = (): { key: string; value: T } => {
    const entry = kept.get(key);
    if (entry) return { key, value: entry.value as T };
    return { key, value: typeof initial === 'function' ? (initial as () => T)() : initial };
  };
  const [held, setHeld] = useState(start);
  // The same form for another thing (the next project, the next note): it starts anew.
  const now = held.key === key ? held : start();
  if (now !== held) setHeld(now);
  const { value } = now;
  const setValue = useCallback<Dispatch<SetStateAction<T>>>(
    (next) => setHeld((old) => ({ key: old.key, value: typeof next === 'function' ? (next as (value: T) => T)(old.value) : next })),
    [],
  );
  useEffect(() => {
    kept.set(key, { value, owner: me });
  }, [key, value, me]);
  useEffect(
    () => () => {
      const entry = kept.get(key);
      if (entry?.owner !== me) return;
      if (isPhone() === layout) kept.delete(key);
      else entry.owner = null;
    },
    [key, me, layout],
  );
  return [value, setValue];
}

/** Another screen: what nobody shows any more is forgotten. */
export function forgetKept(): void {
  kept.forEach((entry, key) => {
    if (entry.owner === null) kept.delete(key);
  });
}
