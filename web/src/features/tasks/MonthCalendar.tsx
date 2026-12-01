// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// A month of days, Monday first (round 10, C5 and E5), written for Eve without a calendar
// library. The small one picks a due date; the large one shows tasks due and Eve's runs.
import { ChevronLeft, ChevronRight } from 'lucide-react';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';

import { currentOptions, formatDate } from '../../ui/datetime';
import { allDayIso, type DayKey, monthGrid, shiftMonth } from './dates';
import { WEEK_ORDER } from './schedule';

interface Props {
  year: number;
  month: number;
  onMonth: (year: number, month: number) => void;
  today: DayKey;
  selected?: DayKey | null;
  onPick: (day: DayKey) => void;
  /** What a day shows under its number in the large calendar. */
  renderDay?: (day: DayKey) => ReactNode;
  size?: 'small' | 'large';
}

export function MonthCalendar({ year, month, onMonth, today, selected, onPick, renderDay, size = 'small' }: Props) {
  const { t } = useTranslation();
  const weeks = monthGrid(year, month);
  const go = (delta: number) => {
    const next = shiftMonth(year, month, delta);
    onMonth(next.year, next.month);
  };
  // Dates are read as UTC midnights, so the date of a key never moves with the zone.
  const label = (day: DayKey) => formatDate(allDayIso(day), { ...currentOptions(), timeZone: 'UTC' });
  return (
    <div className={`tk-cal tk-cal-${size}`}>
      <div className="tk-cal-head">
        <button type="button" className="tk-icon" aria-label={t('tasks.due.prevMonth')} onClick={() => go(-1)}>
          <ChevronLeft aria-hidden="true" />
        </button>
        <strong>{t('tasks.due.month', { month, year })}</strong>
        <button type="button" className="tk-icon" aria-label={t('tasks.due.nextMonth')} onClick={() => go(1)}>
          <ChevronRight aria-hidden="true" />
        </button>
      </div>
      <table className="tk-cal-grid">
        <thead>
          <tr>
            {WEEK_ORDER.map((d) => (
              <th key={d} scope="col" abbr={t(`tasks.schedule.weekday.${d}`)}>
                {t(`tasks.schedule.short.${d}`)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {weeks.map((week) => (
            <tr key={week[0]}>
              {week.map((day) => {
                const outside = Number(day.slice(5, 7)) !== month;
                const classes = [
                  'tk-cal-day',
                  outside ? 'outside' : '',
                  day === today ? 'today' : '',
                  day === selected ? 'selected' : '',
                ]
                  .filter(Boolean)
                  .join(' ');
                return (
                  <td key={day}>
                    <button
                      type="button"
                      className={classes}
                      aria-label={t('tasks.due.pick', { date: label(day) })}
                      aria-pressed={day === selected}
                      aria-current={day === today ? 'date' : undefined}
                      onClick={() => onPick(day)}
                    >
                      <span className="tk-cal-num">{Number(day.slice(8, 10))}</span>
                      {renderDay?.(day)}
                    </button>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
