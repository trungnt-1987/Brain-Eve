// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// When an Eve job runs (round 10, E4): once at a date and time, or "Mỗi [n] [phút, giờ, ngày,
// tuần, tháng]" with weekdays and a time, read back in words. "Nâng cao: cron" takes a 5-field
// cron for schedules the boxes cannot make.
import { useTranslation } from 'react-i18next';

import type { ScheduleInput } from './api';
import { clockText, TIME_STEPS } from './dates';
import {
  ALL_DAYS,
  type Friendly,
  friendlyProblem,
  fromFriendly,
  readback,
  type Unit,
  UNITS,
  WEEK_ORDER,
  WORKDAYS,
} from './schedule';

export interface ScheduleDraft {
  mode: 'once' | 'repeat';
  /** "YYYY-MM-DDTHH:MM" in the job's zone, for once. */
  runAt: string;
  friendly: Friendly;
  advanced: boolean;
  cron: string;
}

/** What to send, or the reason it cannot be sent yet (a key under tasks.schedule.invalid). */
export function draftToSchedule(draft: ScheduleDraft): { schedule: ScheduleInput } | { problem: string } {
  if (draft.mode === 'once') return draft.runAt ? { schedule: { kind: 'once', run_at: draft.runAt } } : { problem: 'once' };
  if (draft.advanced) return draft.cron.trim() ? { schedule: { kind: 'cron', cron: draft.cron.trim() } } : { problem: 'cron' };
  const problem = friendlyProblem(draft.friendly);
  return problem ? { problem } : { schedule: fromFriendly(draft.friendly) };
}

interface Props {
  value: ScheduleDraft;
  onChange: (value: ScheduleDraft) => void;
}

const sameDays = (a: readonly number[], b: readonly number[]) => a.length === b.length && a.every((d) => b.includes(d));

export function ScheduleEditor({ value, onChange }: Props) {
  const { t } = useTranslation();
  const f = value.friendly;
  const setF = (patch: Partial<Friendly>) => onChange({ ...value, friendly: { ...f, ...patch } });
  const toggleDay = (d: number) =>
    setF({ weekdays: f.weekdays.includes(d) ? f.weekdays.filter((x) => x !== d) : [...f.weekdays, d] });
  const problem = value.mode === 'repeat' && !value.advanced ? friendlyProblem(f) : null;
  const tr = (key: string, options?: Record<string, unknown>) => t(key, options ?? {});

  return (
    <div className="tk-sched">
      <div className="tk-seg" role="radiogroup" aria-label={t('tasks.jobForm.when')}>
        {(['once', 'repeat'] as const).map((m) => (
          <button key={m} type="button" role="radio" aria-checked={value.mode === m} onClick={() => onChange({ ...value, mode: m })}>
            {t(`tasks.jobForm.${m}`)}
          </button>
        ))}
      </div>

      {value.mode === 'once' && (
        <label className="tk-field">
          <span>{t('tasks.jobForm.runAt')}</span>
          <input type="datetime-local" required value={value.runAt} onChange={(e) => onChange({ ...value, runAt: e.target.value })} />
        </label>
      )}

      {value.mode === 'repeat' && !value.advanced && (
        <>
          <div className="tk-sched-row">
            <span>{t('tasks.schedule.every')}</span>
            {(f.unit === 'minute' || f.unit === 'hour' || f.unit === 'month') && (
              <input
                type="number"
                className="tk-num"
                aria-label={t('tasks.schedule.every')}
                min={f.unit === 'minute' ? 5 : 1}
                max={f.unit === 'month' ? 12 : undefined}
                value={f.every}
                onChange={(e) => setF({ every: Number(e.target.value) })}
              />
            )}
            <select
              aria-label={t('tasks.schedule.every')}
              value={f.unit}
              onChange={(e) => {
                const unit = e.target.value as Unit;
                setF({ unit, every: unit === 'minute' ? Math.max(5, f.every) : unit === 'month' ? Math.min(12, Math.max(1, f.every)) : unit === 'hour' ? Math.max(1, f.every) : 1 });
              }}
            >
              {UNITS.map((u) => (
                <option key={u} value={u}>
                  {t(`tasks.schedule.units.${u}`)}
                </option>
              ))}
            </select>
            {(f.unit === 'day' || f.unit === 'week' || f.unit === 'month') && (
              <>
                <span>{t('tasks.schedule.at')}</span>
                <select aria-label={t('tasks.schedule.at')} value={f.time} onChange={(e) => setF({ time: e.target.value })}>
                  {!TIME_STEPS.includes(f.time) && <option value={f.time}>{clockText(f.time)}</option>}
                  {TIME_STEPS.map((step) => (
                    <option key={step} value={step}>
                      {clockText(step)}
                    </option>
                  ))}
                </select>
              </>
            )}
          </div>

          {f.unit === 'week' && (
            <div className="tk-sched-days">
              <span>{t('tasks.schedule.onDays')}</span>
              <div className="tk-days" role="group" aria-label={t('tasks.schedule.onDays')}>
                {WEEK_ORDER.map((d) => (
                  <button
                    key={d}
                    type="button"
                    className="tk-day-dot"
                    aria-pressed={f.weekdays.includes(d)}
                    aria-label={t(`tasks.schedule.weekday.${d}`)}
                    onClick={() => toggleDay(d)}
                  >
                    {t(`tasks.schedule.short.${d}`)}
                  </button>
                ))}
              </div>
              <div className="tk-presets">
                <button type="button" className="tk-chip" aria-pressed={sameDays(f.weekdays, WORKDAYS)} onClick={() => setF({ weekdays: [...WORKDAYS] })}>
                  {t('tasks.schedule.presets.workdays')}
                </button>
                <button type="button" className="tk-chip" aria-pressed={sameDays(f.weekdays, ALL_DAYS)} onClick={() => setF({ weekdays: [...ALL_DAYS] })}>
                  {t('tasks.schedule.presets.all')}
                </button>
              </div>
            </div>
          )}

          {f.unit === 'month' && (
            <label className="tk-sched-row">
              <span>{t('tasks.schedule.onDay')}</span>
              <input
                type="number"
                className="tk-num"
                min={1}
                max={31}
                value={f.monthDay}
                onChange={(e) => setF({ monthDay: Number(e.target.value) })}
              />
            </label>
          )}

          {problem ? (
            <p className="error">{t(`tasks.schedule.invalid.${problem}`)}</p>
          ) : (
            <p className="tk-readback">
              <span className="muted">{t('tasks.schedule.readbackLabel')}:</span> <strong>{readback(f, tr, clockText)}</strong>
            </p>
          )}
        </>
      )}

      {value.mode === 'repeat' && (
        <details open={value.advanced} onToggle={(e) => {
          const open = (e.currentTarget as HTMLDetailsElement).open;
          if (open !== value.advanced) onChange({ ...value, advanced: open, cron: value.cron || (fromFriendly(f).cron ?? '') });
        }}>
          <summary>{t('tasks.schedule.advanced')}</summary>
          <label className="tk-field">
            <span>{t('tasks.jobs.cron')}</span>
            <input value={value.cron} maxLength={120} onChange={(e) => onChange({ ...value, cron: e.target.value })} />
            <span className="tk-hint">{t('tasks.jobs.cronHint')}</span>
          </label>
        </details>
      )}
    </div>
  );
}
