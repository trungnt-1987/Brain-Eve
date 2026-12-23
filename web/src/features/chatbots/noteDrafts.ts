// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The owner's note about a customer, from the first key until the server has it (v0.1.29). It lives outside
// the panel: the panel may be closed, or drawn anew because the phone was turned, while a save is on its
// way or after it was refused. Memory only, one note per conversation.
import { useSyncExternalStore } from "react";

import { type ConversationDetail, saveNote } from "./api";
import { plainError } from "./errors";

export interface NoteDraft {
  text: string;
  /** typed: not sent yet; sending; saved: the server has it, the data on screen may be older; failed. */
  state: "typed" | "sending" | "saved" | "failed";
  /** What the server answered, once the note has failed. */
  error: string;
  /** What the server had or was given, as far as this browser knows: another note was written elsewhere. */
  known: string[];
  /** The customer, for a message shown away from the conversation. */
  who: string;
  /** When it was saved, by the counter of ``noteTime``. */
  at: number;
}

const drafts = new Map<number, NoteDraft>();
/** One request at a time for a conversation, so that an older text never arrives last. */
const flying = new Set<number>();
/** The conversations whose note box is on screen: it says itself what went wrong. */
const boxes = new Map<number, number>();
const listeners = new Set<() => void>();
let failed: [number, NoteDraft][] = [];

const tell = () => {
  const now = [...drafts].filter(([id, draft]) => draft.state === "failed" && !boxes.has(id));
  // The same list as before stays the same: the page is not drawn again with each key typed in a note.
  if (now.length !== failed.length || now.some(([, draft], n) => draft !== failed[n]?.[1])) failed = now;
  listeners.forEach((run) => run());
};
const subscribe = (run: () => void) => {
  listeners.add(run);
  return () => void listeners.delete(run);
};
const put = (id: number, draft: NoteDraft | null) => {
  if (draft) drafts.set(id, draft);
  else drafts.delete(id);
  tell();
};

let clock = 0;
/** Taken when the data of a chat is asked for: it holds each note saved before that. */
export const noteTime = (): number => (clock += 1);

export const useNoteDraft = (id: number): NoteDraft | undefined => useSyncExternalStore(subscribe, () => drafts.get(id));
/** The notes that were not saved and whose box is not on screen. */
export const useFailedNotes = (): [number, NoteDraft][] => useSyncExternalStore(subscribe, () => failed);

/** The note box of a conversation is on screen until the returned function runs. */
export function showNoteBox(id: number): () => void {
  boxes.set(id, (boxes.get(id) ?? 0) + 1);
  tell();
  return () => {
    const left = (boxes.get(id) ?? 1) - 1;
    if (left > 0) boxes.set(id, left);
    else boxes.delete(id);
    tell();
  };
}

/** Whether the data on screen (asked for at ``asked``) says more about the note than the draft. */
export const isSettled = (draft: NoteDraft, note: string, asked: number): boolean =>
  (draft.state === "saved" && asked > draft.at) || (draft.state === "failed" && draft.text === note);

/** Not saved, and meanwhile the note was changed elsewhere: the owner chooses which one stays. */
export const isOvertaken = (draft: NoteDraft | undefined, note: string): boolean =>
  draft?.state === "failed" && draft.text !== note && !draft.known.includes(note);

export function typeNote({ id, note, title }: Pick<ConversationDetail, "id" | "note" | "title">, text: string): void {
  const old = drafts.get(id);
  // Back to what the server has: nothing is left to save.
  if (text === note && !flying.has(id) && old?.state !== "saved") return put(id, null);
  const known = [...new Set([...(old?.known ?? []), note])];
  put(id, { text, state: "typed", error: "", known, who: title, at: 0 });
}

export const forgetNote = (id: number): void => {
  if (drafts.has(id)) put(id, null);
};

/** Send what was typed; a refused note is sent again. ``saved`` runs when the server has it. */
export function sendNote(id: number, saved: () => void): void {
  const draft = drafts.get(id);
  if (draft?.state !== "typed" && draft?.state !== "failed") return;
  put(id, { ...draft, state: "sending", error: "" });
  if (!flying.has(id)) void fly(id, saved);
}

async function fly(id: number, saved: () => void): Promise<void> {
  flying.add(id);
  for (let draft = drafts.get(id); draft?.state === "sending"; draft = drafts.get(id)) {
    const { text } = draft;
    const error = await saveNote(id, text).then(
      () => null,
      (err: unknown) => plainError(err),
    );
    const now = drafts.get(id);
    if (!now) break;
    const same = now.text === text;
    if (error === null) put(id, { ...now, known: [...now.known, text], ...(same && { state: "saved", at: noteTime() }) });
    else if (same) put(id, { ...now, state: "failed", error });
  }
  flying.delete(id);
  if (drafts.get(id)?.state === "saved") saved();
}
