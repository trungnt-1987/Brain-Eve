// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// One way to ask "are you sure?" for the whole app (Cổng 3, v0.1.8, UI-006): the old browser box
// (the browser's own confirm box) looked different in every browser and could not be styled or read well by a
// screen reader. `await confirm({ body })` resolves true when the person agrees and false when
// they cancel, press Esc or click away. The dialog itself is drawn by <ConfirmHost /> (one per
// app, mounted in the shell); with no host mounted (a screen under test) the answer is "no".

export interface ConfirmOptions {
  /** The question, short ("Xoá cộng sự này?"). Defaults to a plain "Xác nhận". */
  title?: string;
  /** What will happen, and whether it can be undone. */
  body: string;
  /** The label of the agree button. Defaults to "Đồng ý" (danger: "Xoá"-style labels are better). */
  confirmLabel?: string;
  /** "danger" for deleting, disconnecting, resetting; "default" otherwise. */
  tone?: 'danger' | 'default';
}

export type ConfirmHandler = (options: ConfirmOptions) => Promise<boolean>;

let handler: ConfirmHandler | null = null;

/** The host (or a test) takes over the questions; null gives them back. */
export function setConfirmHandler(next: ConfirmHandler | null): void {
  handler = next;
}

export function confirm(options: ConfirmOptions): Promise<boolean> {
  return handler ? handler(options) : Promise.resolve(false);
}
