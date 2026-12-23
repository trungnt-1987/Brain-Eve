// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// useState for what a person is typing in a form that both layouts draw (v0.1.29). Turning a phone on
// its side changes the layout, which draws the form anew: with a key of its own the text goes with it.
// Closing the form or leaving the screen forgets it. Memory only, nothing is written to the browser.
import { type Dispatch, type SetStateAction, useEffect, useState } from 'react';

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
  const [value, setValue] = useState<T>(() => {
    const entry = kept.get(key);
    if (entry) return entry.value as T;
    return typeof initial === 'function' ? (initial as () => T)() : initial;
  });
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
