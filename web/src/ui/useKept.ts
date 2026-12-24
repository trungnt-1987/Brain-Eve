// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// useState for what a person is typing in a form that both layouts draw (v0.1.29). Turning a phone on
// its side changes the layout, which draws the form anew: with a key of its own the text goes with it.
// Closing the form or leaving the screen forgets it. Memory only, nothing is written to the browser.
import { type Dispatch, type RefObject, type SetStateAction, useCallback, useEffect, useRef, useState } from 'react';

import { sentNow } from '../sending';
import { afterTurn, isPhone, usePhone } from './usePhone';

interface Entry {
  value: unknown;
  /** Who shows it now; null after a change of layout, until the form is drawn again. */
  owner: symbol | null;
  /** The layout it was last shown in. */
  phone: boolean;
  /** One form, however often it is drawn anew. */
  line: symbol;
  /** What it held before the person typed in it; missing: nothing was typed. */
  before?: { value: unknown };
  /** What it held when the form was sent last, and when that was. */
  sent?: { value: unknown; at: number };
  /** Shown in both layouts since the form was opened. */
  turned: boolean;
  /** Changes it in the form that shows it now. */
  change: (next: unknown) => void;
}

const kept = new Map<string, Entry>();

interface Held<T> {
  key: string;
  value: T;
  line: symbol;
  before?: { value: T };
}

/** The person is typing in a field right now: what a form sets meanwhile is their text. */
let typing = false;
const typed = () => (typing = false);
for (const type of ['input', 'change']) {
  document.addEventListener(
    type,
    () => {
      typing = true;
      // Also when a form keeps the event to itself.
      window.setTimeout(typed);
    },
    true,
  );
  document.addEventListener(type, typed);
}
// A form is sent: what its fields hold is on its way.
document.addEventListener(
  'submit',
  (event) => {
    if (!(event.target instanceof HTMLFormElement)) return;
    const texts = [...event.target.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>('input, textarea')].map((el) => el.value);
    kept.forEach((entry) => {
      if (entry.before && texts.some((text) => placesOf(entry.value, (one) => one === text).length > 0)) entry.sent = { value: entry.value, at: sentNow() };
    });
  },
  true,
);

/** The text at one place of a form's value ("name" of "{name, email}"). */
function textAt(value: unknown, path: readonly string[]): string {
  let at = value;
  for (const step of path) at = at && typeof at === 'object' ? (at as Record<string, unknown>)[step] : undefined;
  return typeof at === 'string' ? at : '';
}

function placesOf(value: unknown, is: (text: string) => boolean, path: readonly string[] = []): (readonly string[])[] {
  if (typeof value === 'string') return is(value) ? [path] : [];
  if (!value || typeof value !== 'object' || path.length > 3) return [];
  return Object.entries(value).flatMap(([step, inner]) => placesOf(inner, is, [...path, step]));
}

/** What a value held before the person typed, once the form itself set another one: opened for another
 * thing, saved or cleared, nothing typed is left of it. */
function beforeOf<T>(old: T, next: T, before: { value: T } | undefined): { value: T } | undefined {
  if (!before) return undefined;
  const left = placesOf(old, () => true).some((path) => {
    const text = textAt(old, path);
    return text !== textAt(before.value, path) && text === textAt(next, path);
  });
  return left ? before : undefined;
}

/** ``text`` was typed in a form before the phone was turned: what stood there before that and what was
 * sent since. A sheet drawn after the turn did not see the person type it. */
export function typedBefore(text: string): { before: string; sent?: { text: string; at: number } } | null {
  for (const { value, before, sent, owner, turned } of kept.values()) {
    if (!turned || !before || owner === null) continue;
    for (const path of placesOf(value, (one) => one === text)) {
      const old = textAt(before.value, path);
      if (old !== text) return { before: old, ...(sent && { sent: { text: textAt(sent.value, path), at: sent.at } }) };
    }
  }
  return null;
}

const apply = <T>(next: SetStateAction<T>, value: T): T => (typeof next === 'function' ? (next as (value: T) => T)(value) : next);

/** For what a form says ("not saved: …"): it goes with the form too, but nobody typed it. */
export const useKeptNote = <T>(key: string, initial: T | (() => T)) => useKept(key, initial, false);

export function useKept<T>(key: string, initial: T | (() => T), counts = true): [T, Dispatch<SetStateAction<T>>] {
  const phone = usePhone();
  const [me] = useState(() => Symbol(key));
  const start = (): Held<T> => {
    const entry = kept.get(key);
    // Handed over: nobody shows it, or the one that did is of the layout that goes away right now.
    // A second form with the same key on one screen has a text of its own.
    if (entry && (entry.owner === null || entry.phone !== isPhone()))
      return { key, value: entry.value as T, line: entry.line, before: entry.before as Held<T>['before'] };
    return { key, value: typeof initial === 'function' ? (initial as () => T)() : initial, line: Symbol(key) };
  };
  const [held, setHeld] = useState(start);
  // The same form for another thing (the next project, the next note): it starts anew.
  const now = held.key === key ? held : start();
  if (now !== held) setHeld(now);
  const { value, line, before } = now;
  /** Set once a change of layout took this form away: another one goes on with its text. */
  const left = useRef<{ key: string; line: symbol } | null>(null);
  const setValue = useCallback<Dispatch<SetStateAction<T>>>((next) => {
    const gone = left.current;
    if (!gone) {
      const byHand = typing;
      setHeld((old) => {
        const value = apply(next, old.value);
        if (byHand && counts) return { ...old, value, before: old.before ?? { value: old.value } };
        return { ...old, value, before: beforeOf(old.value, value, old.before) };
      });
      return;
    }
    // An answer that came after the phone was turned ("saved, close the form") goes to the form drawn since.
    const entry = kept.get(gone.key);
    if (entry?.line !== gone.line) return;
    if (entry.owner !== null) return entry.change(next);
    const value = apply(next, entry.value as T);
    entry.before = beforeOf(entry.value, value, entry.before);
    entry.value = value;
  }, [counts]);
  /** The layout this form was last drawn in: one that lives through a turn follows it. */
  const layout = useRef(phone);
  useEffect(() => {
    layout.current = phone;
    left.current = null;
    const old = kept.get(key);
    const same = old?.line === line ? old : undefined;
    kept.set(key, {
      value,
      owner: me,
      phone,
      line,
      before,
      sent: before && same?.sent,
      turned: same !== undefined && (same.turned || same.phone !== phone),
      change: (next) => setValue(next as SetStateAction<T>),
    });
  }, [key, value, line, before, me, phone, setValue]);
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

/** What ``useKeptAnswer`` holds, by the token its form keeps. */
const answers = new WeakMap<object, unknown>();

/** For what the server or the browser gave a form (a sign-in link, a QR code, a picture's preview): it goes
 * with the form as ``useKept`` does. It lies apart from what people type, so that no typed text can ever
 * stand where an address is expected. */
export function useKeptAnswer<T>(key: string, initial: T | (() => T)): [T, (value: T) => void] {
  const [token, setToken] = useKept<object | null>(key, null, false);
  const [first] = useState(initial);
  const setAnswer = useCallback(
    (value: T) => {
      const next = {};
      answers.set(next, value);
      setToken((old) => ((old ? answers.get(old) : first) === value ? old : next));
    },
    [setToken, first],
  );
  return [token ? (answers.get(token) as T) : first, setAnswer];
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
