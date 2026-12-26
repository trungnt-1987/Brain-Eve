// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The connection dropped while Eve was answering (RQA1-04): the frames that would have ended the
// answer never come, so once connected again the page reads from the server what became of it.
// It only reads; a question that never reached Eve is handed back to its writer, not sent again.
import { useMemo, useRef } from 'react';

import { type ChatMessage, type Conversation, currentBrain, listMessages } from '../api';
import { useTurn } from '../ui/useTurn';

/** The question whose answer is awaited, and what was there before it. */
export interface Asked {
  text: string;
  conversationId: string | null;
  /** Its number in the chat, from ``start``. */
  questionId?: number;
  /** An edited question: that one and all after it are replaced. */
  replaceFrom?: number;
  /** The messages on screen when it was sent: number and time. */
  before: Map<number, string>;
  /** The chats listed when it was sent: the one it started is not among them. Null when the list
   * had not come yet: then only a chat as new as the question is its own. */
  chats: Set<string> | null;
  /** When it was sent, by this device's clock. */
  sentAt: number;
}

/** ``answered``: its answer is stored, whole or cut off. ``waiting``: Eve has the question and no
 * answer yet. ``missing``: Eve never got the question. ``unread``: the server did not say. */
export type Lost =
  | { state: 'answered'; answer: ChatMessage }
  | { state: 'waiting' }
  | { state: 'missing' }
  | { state: 'unread' };

export function lostState(asked: Asked, rows: ChatMessage[]): Lost {
  const question =
    rows.find((m) => m.id === asked.questionId) ??
    rows.filter((m) => m.role === 'user' && !m.meta?.steered && m.content === asked.text && isNew(asked, m)).at(-1);
  if (!question) return { state: 'missing' };
  const answer = rows.find((m) => m.role === 'assistant' && m.id > question.id);
  return answer ? { state: 'answered', answer } : { state: 'waiting' };
}

function isNew(asked: Asked, m: ChatMessage): boolean {
  const at = asked.before.get(m.id);
  if (at === undefined) return true;
  // The number of a replaced message can be given out again.
  return asked.replaceFrom !== undefined && m.id >= asked.replaceFrom && at !== m.created_at;
}

/** Eve stops an answer within a few seconds of losing its page: until then it may still come. */
const HELD_MS = [0, 1000, 1500, 2500, 3000];
/** A question not seen after this many looks never arrived. */
const MISSING_LOOKS = 3;
/** How far the clocks of this device and of the server may be apart. */
const CLOCK_SLACK_MS = 2 * 60_000;
/** After that the box is free. A server that has not noticed the drop yet may still finish the
 * answer, so the chat is read a while longer. */
const WATCH_MS = Array.from({ length: 12 }, () => 5000);

export interface FollowOptions {
  /** The chats as listed now, to find the one a first question started. */
  listChats: () => Promise<Conversation[]>;
  /** The stored messages of the chat, once the question or its absence is sure. */
  onRows: (conversationId: string, rows: ChatMessage[]) => void;
  /** What became of the question: the box is free. Called again when a late answer came. */
  onFree: (lost: Lost) => void;
  /** Its work goes on without this page (a workflow run): do not hold the box for it. */
  background?: boolean;
}

/** Read until the answer of ``asked`` is stored or there is nothing left to wait for. ``live``
 * turns false once a newer question, another drop or leaving the page makes this pointless. */
async function followLost(asked: Asked, live: () => boolean, options: FollowOptions): Promise<void> {
  let freed = false;
  const looks = [...HELD_MS, ...WATCH_MS];
  for (let look = 0; look < looks.length; look += 1) {
    if (looks[look]) await new Promise((next) => setTimeout(next, looks[look]));
    if (!live()) return;
    let lost: Lost = { state: 'unread' };
    let rows: ChatMessage[] = [];
    let chat: string | null = null;
    try {
      ({ lost, rows, chat } = await readLost(asked, options.listChats));
    } catch {
      // the next look tries again
    }
    if (!live()) return;
    const missing = lost.state === 'missing';
    if (missing && look + 1 < MISSING_LOOKS) continue;
    if (chat) {
      asked.conversationId = chat;
      options.onRows(chat, rows);
    }
    if (missing || lost.state === 'answered') {
      options.onFree(lost);
      return;
    }
    const held = look + 1 < HELD_MS.length && !(options.background && lost.state === 'waiting');
    if (!freed && !held) {
      freed = true;
      options.onFree(lost);
    }
  }
}

async function readLost(
  asked: Asked,
  listChats: FollowOptions['listChats'],
): Promise<{ lost: Lost; rows: ChatMessage[]; chat: string | null }> {
  if (asked.conversationId) {
    const rows = await listMessages(asked.conversationId);
    return { lost: lostState(asked, rows), rows, chat: asked.conversationId };
  }
  // The first question of a new chat, cut before its ``start``: the chat may exist by now.
  const started = ({ id, created_at: at }: Conversation) =>
    asked.chats ? !asked.chats.has(id) : Date.parse(at) > asked.sentAt - CLOCK_SLACK_MS;
  for (const { id } of (await listChats()).filter(started).slice(0, 3)) {
    const rows = await listMessages(id);
    const lost = lostState(asked, rows);
    if (lost.state !== 'missing') return { lost, rows, chat: id };
  }
  return { lost: { state: 'missing' }, rows: [], chat: null };
}

interface Unsent {
  brain: string | null;
  place: string;
  question: Asked;
}

/** Questions that never reached Eve while another chat was on screen (R3S-02). They stay while the
 * app is open, also when its page is left. ``place``: the page or Trợ lý they were asked on. */
const unsent: Unsent[] = [];

export function keepUnsent(place: string, question: Asked): void {
  unsent.push({ brain: currentBrain(), place, question });
}

/** The ones asked in this chat (null: in a new one), to go back in its box. */
export function takeUnsent<T extends Asked>(place: string, conversationId: string | null): T[] {
  const brain = currentBrain();
  const here = (u: Unsent) => u.brain === brain && u.place === place && u.question.conversationId === conversationId;
  const back = unsent.filter(here);
  for (const one of back) unsent.splice(unsent.indexOf(one), 1);
  return back.map((u) => u.question as T);
}

/** The question a chat page waits for, followed through a dropped connection. */
export function useAsked<T extends Asked>() {
  const asked = useRef<T | null>(null);
  const dropped = useRef(false);
  const turn = useTurn();
  return useMemo(
    () => ({
      sent(question: T) {
        turn();
        dropped.current = false;
        asked.current = question;
      },
      started(conversationId: string, questionId: number) {
        if (asked.current) Object.assign(asked.current, { conversationId, questionId });
      },
      ended() {
        asked.current = null;
      },
      /** The connection is gone. True when an answer was awaited on it. */
      drop(): boolean {
        turn();
        dropped.current = asked.current !== null;
        return dropped.current;
      },
      /** Connected again: find out about the question that was waiting, if there was one. */
      follow(options: (question: T) => FollowOptions) {
        const question = asked.current;
        if (!dropped.current || !question) return;
        dropped.current = false;
        const mine = turn();
        void followLost(question, mine, options(question)).then(() => {
          if (mine()) asked.current = null;
        });
      },
    }),
    [turn],
  );
}
