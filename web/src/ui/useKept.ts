// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// useState for what a person is typing in a form that both layouts draw (v0.1.29). Turning a phone on
// its side changes the layout, which draws the form anew: with a key of its own the text goes with it.
// Closing the form or leaving the screen forgets it. Memory only, nothing is written to the browser.
import { type Dispatch, type RefObject, type SetStateAction, useCallback, useEffect, useRef, useState } from 'react';

import { isPhone, usePhone } from './usePhone';

interface Entry {
  value: unknown;
  /** Who shows it now; null after a change of layout, until the form is drawn again. */
  owner: symbol | null;
  /** The layout it was last shown in. */
  phone: boolean;
}

const kept = new Map<string, Entry>();

export function useKept<T>(key: string, initial: T | (() => T)): [T, Dispatch<SetStateAction<T>>] {
  const phone = usePhone();
  const [me] = useState(() => Symbol(key));
  const start = (): { key: string; value: T } => {
    const entry = kept.get(key);
    // Handed over: nobody shows it, or the one that did is of the layout that goes away right now.
    // A second form with the same key on one screen has a text of its own.
    if (entry && (entry.owner === null || entry.phone !== isPhone())) return { key, value: entry.value as T };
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
  /** The layout this form was last drawn in: one that lives through a turn follows it. */
  const layout = useRef(phone);
  useEffect(() => {
    layout.current = phone;
    kept.set(key, { value, owner: me, phone });
  }, [key, value, me, phone]);
  useEffect(
    () => () => {
      const entry = kept.get(key);
      if (entry?.owner !== me) return;
      if (isPhone() === layout.current) kept.delete(key);
      else entry.owner = null;
    },
    [key, me],
  );
  return [value, setValue];
}

/** A file box that is drawn anew is empty: give it the file that the form still holds. */
export function useFileBox(boxRef: RefObject<HTMLInputElement | null>, file: File | null): void {
  useEffect(() => {
    const el = boxRef.current;
    if (!el || !file || el.files?.length || typeof DataTransfer === 'undefined') return;
    const given = new DataTransfer();
    given.items.add(file);
    el.files = given.files;
  }, [boxRef, file]);
}

/** Another screen: what nobody shows any more is forgotten. */
export function forgetKept(): void {
  kept.forEach((entry, key) => {
    if (entry.owner === null) kept.delete(key);
  });
}
