// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// How a conversation is cut into pieces, the way the Zalo app does it (v0.1.22, owner 19/12):
// - a grey date pill in the middle where a new day starts ("Hôm nay", "Hôm qua", "T2 14/12/2026");
// - messages in a row from the same sender within a few minutes form one run: the name and the
//   avatar show on its first bubble only, the time (hour and minute, no date) on its last bubble.
import { currentOptions, formatDate, sameDay } from '../../ui/datetime';
import type { InboxMessage } from './api';

/** A new run starts after this long without a message, like Zalo's time breaks. */
export const RUN_GAP_MS = 5 * 60 * 1000;

export interface Placed {
  message: InboxMessage;
  /** The first message of a new day: draw the date pill above it. */
  newDay: boolean;
  /** The first bubble of a run: name and avatar. */
  runStart: boolean;
  /** The last bubble of a run: the time under it. */
  runEnd: boolean;
}

function who(m: InboxMessage): string {
  return m.direction === 'in' ? `in:${m.sender_id || m.sender_name}` : m.direction;
}

function time(m: InboxMessage): number {
  const value = new Date(m.at).getTime();
  return Number.isNaN(value) ? 0 : value;
}

/** Same day, same sender and a short gap: the second message continues the first one's run. */
function continues(prev: InboxMessage, next: InboxMessage): boolean {
  return who(prev) === who(next) && sameDay(prev.at, next.at) && Math.abs(time(next) - time(prev)) <= RUN_GAP_MS;
}

export function placeMessages(messages: readonly InboxMessage[]): Placed[] {
  return messages.map((message, i) => {
    const prev = messages[i - 1];
    const next = messages[i + 1];
    return {
      message,
      newDay: !prev || !sameDay(prev.at, message.at),
      runStart: !prev || !continues(prev, message),
      runEnd: !next || !continues(message, next),
    };
  });
}

const WEEKDAY_VI = ['CN', 'T2', 'T3', 'T4', 'T5', 'T6', 'T7'];
const WEEKDAY_EN = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

/** The weekday (0 = Sunday) of ``when`` in the chosen time zone. */
function weekdayOf(when: string, timeZone: string | undefined): number {
  const name = new Intl.DateTimeFormat('en-US', { timeZone, weekday: 'short' }).format(new Date(when));
  const index = WEEKDAY_EN.indexOf(name);
  return index >= 0 ? index : new Date(when).getDay();
}

/**
 * The text of a date pill: "Hôm nay", "Hôm qua", else the short weekday and the date in the chosen
 * date order ("T2 14/12/2026"), in the time zone chosen in Settings. ``now`` is for the tests.
 */
export function dayLabel(
  when: string,
  labels: { today: string; yesterday: string; english: boolean },
  now: Date = new Date(),
): string {
  if (sameDay(when, now)) return labels.today;
  if (sameDay(when, new Date(now.getTime() - 24 * 60 * 60 * 1000))) return labels.yesterday;
  const day = weekdayOf(when, currentOptions().timeZone);
  const names = labels.english ? WEEKDAY_EN : WEEKDAY_VI;
  return `${names[day]} ${formatDate(when)}`;
}
