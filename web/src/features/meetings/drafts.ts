// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Text that a person typed in Cuộc họp and did not save yet (v0.1.30). ``useKept`` carries it through a
// turn of the phone; this keeps it when the screen itself is left (the menu, Back, a link), so that coming
// back finds it. Saving or closing the form forgets it. Memory only, nothing is written to the browser.
import { currentBrain } from '../../api';
import { useKept } from '../../ui/useKept';

const drafts = new Map<string, unknown>();
for (const over of ['eve:sign-out', 'eve:session-ended']) window.addEventListener(over, () => drafts.clear());

const idOf = (key: string) => `${currentBrain() ?? ''}/${key}`;
/** ``key`` itself and what lies under it ("form", "form.name"). */
const under = (id: string, key: string) => id === idOf(key) || id.startsWith(`${idOf(key)}.`);
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

export function useDraft<T>(key: string, initial: T | (() => T)): [T, (value: T) => void] {
  const first = () => (typeof initial === 'function' ? (initial as () => T)() : initial);
  const [value, setValue] = useKept<T>(key, () => (drafts.has(idOf(key)) ? (drafts.get(idOf(key)) as T) : first()));
  return [
    value,
    (next) => {
      if (same(next, first())) drafts.delete(idOf(key));
      else drafts.set(idOf(key), next);
      setValue(() => next);
    },
  ];
}

/** Whether something typed under ``key`` is not saved. */
export const hasDraft = (key: string): boolean => [...drafts.keys()].some((id) => under(id, key));

export function forgetDraft(key: string): void {
  for (const id of drafts.keys()) if (under(id, key)) drafts.delete(id);
}
