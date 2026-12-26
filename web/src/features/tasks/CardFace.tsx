// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The face of a task card (round 10, C2): title; due date, red when overdue; labels; subtask
// progress; small icons for high priority, links and Eve. Every icon has words for screen
// readers. The project name shows only when the board is not filtered to one project.
import { AlertTriangle, Bot, CalendarClock, Link2, ListChecks, UserRound } from 'lucide-react';
import { type KeyboardEvent, memo } from 'react';
import { useTranslation } from 'react-i18next';

import type { Project } from '../projects/api';
import { ProjectLabel } from '../projects/labels';
import { currentOptions, formatDayMonth, formatTime } from '../../ui/datetime';
import { useDisplay } from '../../ui/display';
import type { Card } from './api';
import { allDayIso, cardDay, isOverdue } from './dates';

interface Props {
  card: Card;
  now: Date;
  timeZone: string;
  project?: Project;
  /** Open the card's drawer (the title is the button). */
  onOpen: (card: Card) => void;
  /** Alt+arrows move the focused card between columns and up or down (keyboard drag). */
  onKey?: (card: Card, event: KeyboardEvent<HTMLButtonElement>) => void;
}

export function dueText(card: Card, timeZone: string): string {
  const day = cardDay(card, timeZone);
  if (!day || !card.due_at) return '';
  const date = formatDayMonth(allDayIso(day), { ...currentOptions(), timeZone: 'UTC' });
  return card.due_all_day ? date : `${date} ${formatTime(card.due_at, { ...currentOptions(), timeZone })}`;
}

/** A board of hundreds of cards is one of these for each: drawn anew only when its card changes. */
export const CardFace = memo(function CardFace({ card, now, timeZone, project, onOpen, onKey }: Props) {
  const { t } = useTranslation();
  useDisplay(); // the date order and the clock of Settings > Hiển thị
  const subtasks = card.subtasks ?? [];
  const done = subtasks.filter((s) => s.done).length;
  const late = isOverdue(card, now, timeZone);
  const eve = card.assignee === 'eve' || card.eve_state;
  const eveLabel =
    card.eve_state === 'running'
      ? t('tasks.card.eveWorking')
      : card.eve_state === 'done'
        ? t('tasks.card.eveDone')
        : card.eve_state === 'failed'
          ? t('tasks.card.eveFailed')
          : t('tasks.card.eveQueued');
  return (
    <>
      <button
        type="button"
        className="tk-face-title"
        aria-label={t('tasks.card.open', { title: card.title })}
        aria-describedby="tk-drag-hint"
        onClick={() => onOpen(card)}
        onKeyDown={onKey && ((event) => onKey(card, event))}
      >
        <span>{card.title}</span>
      </button>
      {project && <ProjectLabel project={project} />}
      <span className="tk-face-meta">
        {card.due_at && (
          <span className={late ? 'tk-due-chip late' : 'tk-due-chip'}>
            <CalendarClock aria-hidden="true" />
            {dueText(card, timeZone)}
            {late && <span className="visually-hidden">{t('tasks.card.overdue')}</span>}
          </span>
        )}
        {card.member_name && (
          <span className="tk-face-icon tk-face-person" title={t('tasks.card.person', { name: card.member_name })}>
            <UserRound aria-hidden="true" />
            <span className="visually-hidden">{t('tasks.card.person', { name: card.member_name })}</span>
            <span aria-hidden="true">{card.member_name}</span>
          </span>
        )}
        {subtasks.length > 0 && (
          <span className="tk-face-icon" title={t('tasks.card.subtasks', { done, total: subtasks.length })}>
            <ListChecks aria-hidden="true" />
            <span aria-hidden="true">
              {done}/{subtasks.length}
            </span>
            <span className="visually-hidden">{t('tasks.card.subtasks', { done, total: subtasks.length })}</span>
          </span>
        )}
        {card.priority === 'high' && (
          <span className="tk-face-icon tk-high" title={t('tasks.card.high')}>
            <AlertTriangle aria-hidden="true" />
            <span className="visually-hidden">{t('tasks.card.high')}</span>
          </span>
        )}
        {(card.link_count ?? 0) > 0 && (
          <span className="tk-face-icon" title={t('tasks.card.links', { count: card.link_count })}>
            <Link2 aria-hidden="true" />
            <span className="visually-hidden">{t('tasks.card.links', { count: card.link_count })}</span>
          </span>
        )}
        {eve && (
          <span className={`tk-face-icon tk-eve tk-eve-${card.eve_state ?? 'queued'}`} title={eveLabel}>
            <Bot aria-hidden="true" />
            <span className="visually-hidden">{eveLabel}</span>
          </span>
        )}
      </span>
      {card.labels.length > 0 && (
        <span className="tk-face-labels">
          {card.labels.map((label) => (
            <span key={label} className="tag">
              {label}
            </span>
          ))}
        </span>
      )}
    </>
  );
});
