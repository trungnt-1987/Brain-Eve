// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// What the app sent to the server (v0.1.29): a form that was sent asks here whether that was saved, so
// that its text is not dropped as "sent" when the server refused it or when nothing went out yet.

/** One place per request, in the order they went out: undefined while the answer is awaited. */
const answers: (boolean | undefined)[] = [];

/** Follow one request that changes something on the server. */
export function follow<T>(answer: Promise<T>): Promise<T> {
  const place = answers.push(undefined) - 1;
  answer.then(
    () => (answers[place] = true),
    () => (answers[place] = false),
  );
  return answer;
}

/** The moment a form is sent, for ``wasSaved`` later. */
export const sentNow = (): number => answers.length;

/** Whether what was sent at that moment reached the server: saved, or still on its way. */
export const wasSaved = (at: number): boolean => at < answers.length && answers[at] !== false;
