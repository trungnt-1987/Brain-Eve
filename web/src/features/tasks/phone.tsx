// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Nhiệm vụ on a phone (04/12, compact layout v0.1.29): the lists as tiles two in a row, then one
// list at a time with one row per card. The chosen list lives in the address (?list=...), so the
// phone's own back gesture goes back to the lists.
import { AlertTriangle, Bot, ListChecks } from 'lucide-react';
import { useTranslation } from 'react-i18next';

import { PhoneItem, PhoneTick } from '../../ui/phoneKit';
import type { SheetEntry } from '../../ui/Sheet';
import type { Card } from './api';
import { dueText } from './CardFace';
import { isOverdue } from './dates';

export { PHONE_QUERY, usePhone } from '../../ui/usePhone';

/** One card as a row: the tick, the title, when it is due, and the rest behind "⋯". */
export function TaskRow({
  card,
  now,
  timeZone,
  project,
  menu,
  onOpen,
  onTick,
}: {
  card: Card;
  now: Date;
  timeZone: string;
  /** The project's name, where cards of several projects stand together. */
  project?: string;
  menu?: readonly SheetEntry[];
  onOpen: () => void;
  onTick?: (done: boolean) => void;
}) {
  const { t } = useTranslation();
  const subtasks = card.subtasks ?? [];
  const late = isOverdue(card, now, timeZone);
  const done = subtasks.filter((s) => s.done).length;
  const parts = [
    card.due_at &&
      (late ? (
        <em key="due">
          {dueText(card, timeZone)}
          <span className="visually-hidden"> {t('tasks.card.overdue')}</span>
        </em>
      ) : (
        dueText(card, timeZone)
      )),
    card.member_name,
    project,
    card.labels.join(', '),
  ].filter(Boolean);
  return (
    <PhoneItem
      className={`long${card.column === 'done' ? ' done' : ''}`}
      mark={onTick ? <PhoneTick label={card.title} checked={card.column === 'done'} onChange={onTick} /> : undefined}
      title={card.title}
      sub={parts.length > 0 ? parts.map((part, i) => <span key={i}>{i > 0 && ' · '}{part}</span>) : undefined}
      onOpen={onOpen}
      right={
        <span className="tk-ph-marks">
          {card.priority === 'high' && (
            <>
              <AlertTriangle aria-hidden="true" className="err" />
              <span className="visually-hidden">{t('tasks.card.high')}</span>
            </>
          )}
          {subtasks.length > 0 && (
            <>
              <ListChecks aria-hidden="true" />
              <span aria-hidden="true">
                {done}/{subtasks.length}
              </span>
              <span className="visually-hidden">{t('tasks.card.subtasks', { done, total: subtasks.length })}</span>
            </>
          )}
          {(card.assignee === 'eve' || card.eve_state) && (
            <>
              <Bot aria-hidden="true" className={card.eve_state === 'failed' ? 'err' : 'brand'} />
              <span className="visually-hidden">{t(`tasks.phone.eveIs.${card.eve_state ?? 'queued'}`)}</span>
            </>
          )}
        </span>
      }
      menu={menu}
      menuName={card.title}
    />
  );
}
