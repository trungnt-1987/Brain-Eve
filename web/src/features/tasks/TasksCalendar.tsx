// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The month view of both tabs (round 10, E5): tasks due on each day and Eve's runs ahead,
// Monday first; a click on a day lists what falls on it. Paused jobs have no runs ahead.
import { Bot } from 'lucide-react';
import { type ReactNode, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { currentOptions, formatLongDate, formatTime } from '../../ui/datetime';
import { PhoneItem } from '../../ui/phoneKit';
import { type Card, type Job, type Upcoming, upcomingRuns } from './api';
import { allDayIso, cardDay, type DayKey, dayKey, localToIso, monthGrid, monthOf } from './dates';
import { MonthCalendar } from './MonthCalendar';

interface Props {
  cards: Card[];
  jobs: Job[];
  now: Date;
  timeZone: string;
  onOpenCard: (id: string) => void;
  onOpenJob: (job: Job) => void;
  /** On a phone this is a whole row (<li>). */
  renderCard: (card: Card) => ReactNode;
  phone?: boolean;
}

export function TasksCalendar({ cards, jobs, now, timeZone, onOpenCard, onOpenJob, renderCard, phone = false }: Props) {
  const { t } = useTranslation();
  const today = dayKey(now, timeZone);
  const [shown, setShown] = useState(() => monthOf(today));
  const [day, setDay] = useState<DayKey | null>(phone ? today : null);
  // Runs ahead, with the month they were asked for: a reply for another month is not shown.
  const [runs, setRuns] = useState<{ month: string; list: Upcoming[] }>({ month: '', list: [] });
  const monthId = `${shown.year}-${shown.month}`;
  const byId = useMemo(() => new Map(jobs.map((j) => [j.id, j])), [jobs]);

  useEffect(() => {
    const weeks = monthGrid(shown.year, shown.month);
    const first = weeks[0]?.[0] ?? today;
    const last = weeks[weeks.length - 1]?.[6] ?? today;
    const start = new Date(localToIso(first, '00:00', timeZone));
    const end = new Date(localToIso(last, '23:59', timeZone));
    if (end < now) return undefined; // a month gone by has no runs ahead
    let active = true;
    const month = `${shown.year}-${shown.month}`;
    upcomingRuns(start, end, timeZone)
      .then((list) => {
        if (active) setRuns({ month, list });
      })
      .catch(() => {
        if (active) setRuns({ month, list: [] });
      });
    return () => {
      active = false;
    };
    // ``now`` moves every minute; the month is what matters.
  }, [shown.year, shown.month, timeZone]); // eslint-disable-line react-hooks/exhaustive-deps

  const mine = runs.month === monthId ? runs.list.filter((r) => byId.has(r.job_id)) : [];
  const dueOn = (d: DayKey) => cards.filter((c) => cardDay(c, timeZone) === d);
  const runsOn = (d: DayKey) => mine.filter((r) => r.day === d);

  return (
    <div className="tk-calendar">
      <MonthCalendar
        size="large"
        year={shown.year}
        month={shown.month}
        onMonth={(year, month) => setShown({ year, month })}
        today={today}
        selected={day}
        onPick={setDay}
        renderDay={(d) => {
          const due = dueOn(d).length;
          const count = runsOn(d).reduce((n, r) => n + r.count, 0);
          return (
            <>
              {due > 0 && <span className="tk-cal-badge">{t('tasks.eveTab.cardsDue', { count: due })}</span>}
              {count > 0 && <span className="tk-cal-badge eve">{t('tasks.eveTab.calendarDay', { count })}</span>}
            </>
          );
        }}
      />
      {phone && day && (
        <section aria-live="polite">
          <h2 className="ph-h">{formatLongDate(allDayIso(day), { ...currentOptions(), timeZone: 'UTC' })}</h2>
          {dueOn(day).length + runsOn(day).length === 0 ? (
            <p className="ph-empty">{t('tasks.eveTab.nothingThatDay')}</p>
          ) : (
            <ul className="ph-list">
              {dueOn(day).map(renderCard)}
              {runsOn(day).map((run) => {
                const job = byId.get(run.job_id);
                return (
                  job && (
                    <PhoneItem
                      key={`${run.job_id}-${run.day}`}
                      icon={Bot}
                      title={job.name}
                      sub={[
                        formatTime(run.first_at, { ...currentOptions(), timeZone }),
                        run.count > 1 ? t('tasks.eveTab.calendarDay', { count: run.count }) : '',
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                      go
                      onOpen={() => (job.card_id ? onOpenCard(job.card_id) : onOpenJob(job))}
                    />
                  )
                );
              })}
            </ul>
          )}
        </section>
      )}
      {!phone && day && (
        <section className="tk-day" aria-live="polite">
          <h2>{formatLongDate(allDayIso(day), { ...currentOptions(), timeZone: 'UTC' })}</h2>
          <ul>
            {dueOn(day).map((card) => (
              <li key={card.id} className={`tk-row prio-${card.priority}`}>
                <div className="tk-row-body">{renderCard(card)}</div>
              </li>
            ))}
            {runsOn(day).map((run) => {
              const job = byId.get(run.job_id);
              if (!job) return null;
              return (
                <li key={`${run.job_id}-${run.day}`} className="tk-row">
                  <button
                    type="button"
                    className="tk-face-title"
                    onClick={() => (job.card_id ? onOpenCard(job.card_id) : onOpenJob(job))}
                  >
                    {formatTime(run.first_at, { ...currentOptions(), timeZone })} · {job.name}
                    {run.count > 1 && ` (${t('tasks.eveTab.calendarDay', { count: run.count })})`}
                  </button>
                </li>
              );
            })}
          </ul>
          {dueOn(day).length === 0 && runsOn(day).length === 0 && <p className="tk-hint">{t('tasks.eveTab.nothingThatDay')}</p>}
        </section>
      )}
    </div>
  );
}
