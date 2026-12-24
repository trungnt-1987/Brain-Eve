// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Who a task was given to and the meeting it comes from (v0.1.30), for the drawer of a card.
import { useEffect, useState } from 'react';

import { ApiError } from '../../api';
import { getMeeting, listMembers, type Member, nameAmong } from '../meetings/api';
import type { Card } from './api';

/** The directory of members, by name; empty while it loads or when nobody is in it. */
export function useMembers(): readonly Member[] {
  const [members, setMembers] = useState<readonly Member[]>([]);
  useEffect(() => {
    let active = true;
    listMembers()
      .then((rows) => {
        if (active) setMembers(rows);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);
  return members;
}

/** The choices for a card. Empty: there is nobody to give it to. */
export function personOptions(card: Card, members: readonly Member[], nobody: string): { value: string; label: string }[] {
  const gone = card.member_name && !members.some((m) => m.id === card.member_id);
  if (members.length === 0 && !gone) return [];
  return [
    // Someone who left the directory keeps their name on the card.
    { value: '', label: gone && !card.member_id ? (card.member_name ?? '') : nobody },
    ...(gone && card.member_id ? [{ value: card.member_id, label: card.member_name ?? '' }] : []),
    ...members.map((m) => ({ value: m.id, label: nameAmong(m, members) })),
  ];
}

/** The name of the meeting; ``gone`` once it is in the trash or removed; null while it is not known. */
export function useCardMeeting(id: string | null): { title: string; gone: boolean } | null {
  const [found, setFound] = useState<{ id: string; title: string; gone: boolean } | null>(null);
  useEffect(() => {
    if (!id) return;
    let active = true;
    getMeeting(id)
      .then((meeting) => {
        if (active) setFound({ id, title: meeting.title, gone: meeting.deleted_at !== null });
      })
      .catch((err: unknown) => {
        if (active && err instanceof ApiError && err.status === 404) setFound({ id, title: '', gone: true });
      });
    return () => {
      active = false;
    };
  }, [id]);
  return found?.id === id ? found : null;
}
