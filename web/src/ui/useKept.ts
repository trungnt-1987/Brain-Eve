// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// useState for what a person is typing in a form that both layouts draw (v0.1.29). Turning a phone on
// its side changes the layout, which draws the form anew: with a key of its own the text goes with it.
// Closing the form or leaving the screen forgets it. Memory only, nothing is written to the browser.
import { type Dispatch, type RefObject, type SetStateAction, useCallback, useEffect, useRef, useState } from 'react';

import { afterTurn, isPhone, usePhone } from './usePhone';

interface Entry {
  value: unknown;
  /** Who shows it now; null after a change of layout, until the form is drawn again. */
  owner: symbol | null;
  /** The layout it was last shown in. */
  phone: boolean;
  /** One form, however often it is drawn anew. */
  line: symbol;
  /** Changes it in the form that shows it now. */
  change: (next: unknown) => void;
}

const kept = new Map<string, Entry>();

interface Held<T> {
  key: string;
  value: T;
  line: symbol;
}

const apply = <T>(next: SetStateAction<T>, value: T): T => (typeof next === 'function' ? (next as (value: T) => T)(value) : next);

export function useKept<T>(key: string, initial: T | (() => T)): [T, Dispatch<SetStateAction<T>>] {
  const phone = usePhone();
  const [me] = useState(() => Symbol(key));
  const start = (): Held<T> => {
    const entry = kept.get(key);
    // Handed over: nobody shows it, or the one that did is of the layout that goes away right now.
    // A second form with the same key on one screen has a text of its own.
    if (entry && (entry.owner === null || entry.phone !== isPhone())) return { key, value: entry.value as T, line: entry.line };
    return { key, value: typeof initial === 'function' ? (initial as () => T)() : initial, line: Symbol(key) };
  };
  const [held, setHeld] = useState(start);
  // The same form for another thing (the next project, the next note): it starts anew.
  const now = held.key === key ? held : start();
  if (now !== held) setHeld(now);
  const { value, line } = now;
  /** Set once a change of layout took this form away: another one goes on with its text. */
  const left = useRef<{ key: string; line: symbol } | null>(null);
  const setValue = useCallback<Dispatch<SetStateAction<T>>>((next) => {
    const gone = left.current;
    if (!gone) {
      setHeld((old) => ({ ...old, value: apply(next, old.value) }));
      return;
    }
    // An answer that came after the phone was turned ("saved, close the form") goes to the form drawn since.
    const entry = kept.get(gone.key);
    if (entry?.line !== gone.line) return;
    if (entry.owner === null) entry.value = apply(next, entry.value as T);
    else entry.change(next);
  }, []);
  /** The layout this form was last drawn in: one that lives through a turn follows it. */
  const layout = useRef(phone);
  useEffect(() => {
    layout.current = phone;
    left.current = null;
    kept.set(key, { value, owner: me, phone, line, change: (next) => setValue(next as SetStateAction<T>) });
  }, [key, value, line, me, phone, setValue]);
  useEffect(
    () => () => {
      const entry = kept.get(key);
      if (entry?.owner !== me) return;
      if (isPhone() === layout.current) kept.delete(key);
      else {
        entry.owner = null;
        left.current = { key, line: entry.line };
      }
    },
    [key, me],
  );
  return [value, setValue];
}

/** A dialog closed for good also forgets what was open in it and only the other layout draws: the
 * entries whose key starts with ``prefix``. */
export function useForget(prefix: string): void {
  const phone = usePhone();
  const layout = useRef(phone);
  useEffect(() => {
    layout.current = phone;
  }, [phone]);
  useEffect(
    () => () => {
      if (isPhone() === layout.current) forgetKept(prefix);
    },
    [prefix],
  );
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
export function forgetKept(prefix = ''): void {
  kept.forEach((entry, key) => {
    if (entry.owner === null && key.startsWith(prefix)) kept.delete(key);
  });
}

// Back in the layout that showed a form, and it did not come back: it was closed in the meantime. Later it
// opens empty. One that only the other layout shows waits, however long the phone stays turned.
afterTurn(() => {
  const phone = isPhone();
  kept.forEach((entry, key) => {
    if (entry.owner === null && entry.phone === phone) kept.delete(key);
  });
});
