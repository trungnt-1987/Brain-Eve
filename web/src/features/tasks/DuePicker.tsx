// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Due date of a card (round 10, C5): quick buttons, a month calendar from Monday, an optional
// time in 30-minute steps (none = the whole day) and "Nhắc tôi trước".
import { CalendarDays } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { currentOptions, formatLongDate } from '../../ui/datetime';
import { addDays, allDayIso, cardDay, clockOf, clockText, type DayKey, dayKey, localToIso, monthOf, nextMonday, TIME_STEPS } from './dates';
import { MonthCalendar } from './MonthCalendar';

export interface DueValue {
  due_at: string | null;
  due_all_day: boolean;
  remind_minutes: number | null;
}

/** "Nhắc tôi trước" choices, in minutes before the due time. */
export const REMIND_CHOICES: readonly { minutes: number | null; key: string }[] = [
  { minutes: null, key: 'remindNone' },
  { minutes: 0, key: 'remindAt' },
  { minutes: 15, key: 'remind15' },
  { minutes: 60, key: 'remind60' },
  { minutes: 1440, key: 'remindDay' },
];

interface Props {
  value: DueValue;
  onChange: (value: DueValue) => void;
  timeZone: string;
  now?: Date;
}

export function DuePicker({ value, onChange, timeZone, now = new Date() }: Props) {
  const { t } = useTranslation();
  const today = dayKey(now, timeZone);
  const day = cardDay(value, timeZone);
  const clock = value.due_at && !value.due_all_day ? clockOf(value.due_at, timeZone) : '';
  const [open, setOpen] = useState(false);
  const [shown, setShown] = useState(() => monthOf(day ?? today));

  function set(next: DayKey | null, time: string = clock) {
    if (next === null) {
      onChange({ due_at: null, due_all_day: false, remind_minutes: null });
      return;
    }
    onChange({
      due_at: time ? localToIso(next, time, timeZone) : allDayIso(next),
      due_all_day: !time,
      remind_minutes: value.remind_minutes,
    });
  }

  const quick: [string, DayKey][] = [
    ['today', today],
    ['tomorrow', addDays(today, 1)],
    ['nextMonday', nextMonday(today)],
  ];

  return (
    <div className="tk-due">
      <div className="tk-due-quick" role="group" aria-label={t('tasks.drawer.due')}>
        {quick.map(([key, target]) => (
          <button
            key={key}
            type="button"
            className="tk-chip"
            aria-pressed={day === target}
            onClick={() => set(target)}
          >
            {t(`tasks.due.${key}`)}
          </button>
        ))}
        <button type="button" className="tk-chip" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
          <CalendarDays aria-hidden="true" />
          {day ? formatLongDate(allDayIso(day), { ...currentOptions(), timeZone: 'UTC' }) : t('tasks.due.none')}
        </button>
        {day && (
          <button type="button" className="tk-chip tk-chip-quiet" onClick={() => set(null)}>
            {t('tasks.due.clear')}
          </button>
        )}
      </div>
      {open && (
        <MonthCalendar
          year={shown.year}
          month={shown.month}
          onMonth={(year, month) => setShown({ year, month })}
          today={today}
          selected={day}
          onPick={(picked) => {
            set(picked);
            setOpen(false);
          }}
        />
      )}
      {day && (
        <div className="tk-due-row">
          <label>
            <span>{t('tasks.due.time')}</span>
            <select value={clock} onChange={(e) => set(day, e.target.value)}>
              <option value="">{t('tasks.due.noTime')}</option>
              {clock && !TIME_STEPS.includes(clock) && <option value={clock}>{clockText(clock)}</option>}
              {TIME_STEPS.map((step) => (
                <option key={step} value={step}>
                  {clockText(step)}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>{t('tasks.due.remind')}</span>
            <select
              value={value.remind_minutes === null ? '' : String(value.remind_minutes)}
              onChange={(e) =>
                onChange({ ...value, remind_minutes: e.target.value === '' ? null : Number(e.target.value) })
              }
            >
              {REMIND_CHOICES.map((choice) => (
                <option key={choice.key} value={choice.minutes === null ? '' : String(choice.minutes)}>
                  {t(`tasks.due.${choice.key}`)}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
      {day && value.remind_minutes !== null && <p className="tk-hint">{t('tasks.due.remindNote')}</p>}
    </div>
  );
}

