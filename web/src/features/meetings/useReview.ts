// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The draft of a meeting on this page (v0.1.30, EVE-171, EVE-172). A change shows at once; changes are
// sent one after the other, and approving waits until the last of them has arrived.
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  addTask,
  approveReview,
  getMeeting,
  getReview,
  type Meeting,
  type NoteKind,
  patchTask,
  putNotes,
  readMeeting,
  type Review,
  type Task,
  type TaskPatch,
} from './api';
import { ApiError } from '../../api';
import { confirm } from '../../ui/confirm';
import { meetingError } from './common';

export interface ReviewDesk {
  /** null while it is loading, or when there is none. */
  review: Review | null;
  error: string | null;
  busy: boolean;
  change: (task: Task, patch: TaskPatch) => void;
  add: (text: string) => void;
  /** ``before``: the lines this began with. False when it was not written. */
  writeNotes: (kind: NoteKind, texts: string[], before: string[]) => Promise<boolean>;
  /** What was changed last is saved; false when it was refused, and the reason is on show. */
  settled: () => Promise<boolean>;
  approve: () => void;
  /** Have Eve write the draft (again). */
  write: () => Promise<void>;
  reload: () => void;
}

export function useReview(meeting: Meeting, onChanged: (meeting: Meeting) => void): ReviewDesk {
  const { t } = useTranslation();
  const { id, status } = meeting;
  const has = status === 'draft' || status === 'approved';
  const [review, setReview] = useState<Review | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const chain = useRef<Promise<unknown>>(Promise.resolve());
  /** Changes on their way, and whether one of them was refused. */
  const burst = useRef({ waiting: 0, refused: false });

  /** What is on show right now, for the moment the button was pressed in. */
  const shown = useRef<Review | null>(null);
  useEffect(() => {
    shown.current = review;
  }, [review]);

  const load = useCallback(() => getReview(id).then(setReview), [id]);
  const reload = useCallback(() => {
    load().catch((err: unknown) => setError(meetingError(err, t)));
  }, [load, t]);
  useEffect(() => {
    if (!has) return;
    let active = true;
    getReview(id)
      .then((next) => {
        if (active) setReview(next);
      })
      .catch((err: unknown) => {
        if (active) setError(meetingError(err, t));
      });
    return () => {
      active = false;
      setReview(null);
    };
  }, [id, has, status, t]);

  const setTask = (task: number, more: Partial<Task>) =>
    setReview((now) => now && { ...now, tasks: now.tasks.map((one) => (one.id === task ? { ...one, ...more } : one)) });

  /** One change after the other. A refused one shows why and what the server holds. */
  function send(work: () => Promise<unknown>): Promise<boolean> {
    const now = burst.current;
    if (now.waiting === 0) {
      now.refused = false;
      setError(null);
    }
    now.waiting += 1;
    const run = chain.current.then(async () => {
      try {
        await work();
        return true;
      } catch (err) {
        now.refused = true;
        await load().catch(() => undefined);
        setError(meetingError(err, t));
        // Approved, moved to the trash or read anew elsewhere: show what it is now.
        if (err instanceof ApiError && err.details.status !== undefined) await getMeeting(id).then(onChanged, () => undefined);
        return false;
      } finally {
        now.waiting -= 1;
      }
    });
    chain.current = run;
    return run;
  }

  const change = (task: Task, patch: TaskPatch) => {
    const { member, ...rest } = patch;
    setTask(task.id, { ...rest, ...(member !== undefined && { member_id: member?.id ?? null, name: member?.name ?? '' }), ...('due' in patch && { due_other: [] }) });
    void send(async () => {
      const saved = await patchTask(id, task.id, patch);
      if (burst.current.waiting === 1) setTask(task.id, saved);
    });
  };

  /** The same block was changed on another page: the person sees that text and says which one stays. */
  async function writeNotes(kind: NoteKind, texts: string[], before: string[]): Promise<boolean> {
    let written = true;
    const sent = await send(async () => {
      for (let known = before; ; ) {
        try {
          const notes = await putNotes(id, kind, texts, known);
          setReview((now) => now && { ...now, notes: [...now.notes.filter((n) => n.kind !== kind), ...notes] });
          return;
        } catch (err) {
          if (!(err instanceof ApiError) || err.details.reason !== 'changed_meanwhile') throw err;
          known = (await getReview(id)).notes.filter((n) => n.kind === kind).map((n) => n.text);
          const agreed = await confirm({
            title: t('meetings.review.elsewhereTitle'),
            body: [t('meetings.review.elsewhereText'), ...(known.length > 0 ? known : [t(`meetings.review.empty.${kind}`)])].join('\n\n'),
            confirmLabel: t('meetings.review.elsewhereKeep'),
            tone: 'danger',
          });
          if (!agreed) {
            written = false;
            return;
          }
        }
      }
    });
    return sent && written;
  }

  return {
    review: has ? review : null,
    error,
    busy,
    change,
    add: (text) =>
      void send(async () => {
        const task = await addTask(id, text);
        setReview((now) => now && { ...now, tasks: [...now.tasks, task] });
      }),
    writeNotes,
    settled: async () => {
      const waiting = burst.current.waiting > 0;
      setBusy(true);
      await chain.current;
      setBusy(false);
      return !(waiting && burst.current.refused);
    },
    approve: () => {
      setBusy(true);
      // What is still on its way when the button is pressed must have been taken, or it is looked at again.
      const waiting = burst.current.waiting > 0;
      void chain.current
        .then(() => new Promise((drawn) => window.setTimeout(drawn)))
        .then(() => (waiting && burst.current.refused) || (shown.current !== null && send(async () => onChanged(await approveReview(id, shown.current ?? { notes: [], tasks: [] })))))
        .finally(() => setBusy(false));
    },
    write: async () => {
      setBusy(true);
      try {
        onChanged(await readMeeting(id));
        setError(null);
      } catch (err) {
        setError(meetingError(err, t));
      }
      setBusy(false);
    },
    reload,
  };
}
