// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Settings > Mức dùng (v0.1.0, F12): tokens and turns by period, grouped by Model, provider,
// assistant, chat or source. Counts only (Eve keeps no price list); plain divs for the chart,
// no library.
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { currentOptions, formatDayMonth } from '../../ui/datetime';
import { GROUPS, type Group, getUsage, PERIODS, type Period, type UsageReport, type UsageRow } from './api';
import './usageI18n';
import './usage.css';

const number = (n: number, locale: string) => new Intl.NumberFormat(locale).format(Math.round(n));
// One way to write numbers on this screen (UI-036): the interface language's separators, also for
// the percentage, and the day as the owner's date format ("01/12"), not "12-01".
const percent = (n: number, locale: string) => new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(n);
const dayLabel = (day: string) => formatDayMonth(`${day}T00:00:00Z`, { ...currentOptions(), timeZone: 'UTC' });

export function UsagePage() {
  const { t, i18n } = useTranslation();
  const locale = i18n.language;
  const [period, setPeriod] = useState<Period>('this_month');
  const [group, setGroup] = useState<Group>('model');
  const [report, setReport] = useState<UsageReport | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let alive = true;
    getUsage(period, group).then(
      (value) => {
        if (!alive) return;
        setFailed(false);
        setReport(value);
      },
      () => alive && setFailed(true),
    );
    return () => {
      alive = false;
    };
  }, [period, group]);

  /** The name of a row: the Model or chat name, or what the page calls the unnamed ones. */
  function name(row: UsageRow): string {
    if (row.key === '~other') return t('usage.other');
    if (row.label) return row.label;
    // Work no chat holds (customer chatbots, background jobs, pictures) is keyed "".
    if (group === 'source' || row.key.startsWith('@')) {
      return t(`usage.sourceNames.${row.key.replace(/^@/, '')}`, { defaultValue: row.key });
    }
    if (group === 'assistant') return t('usage.core');
    return t('usage.unknown');
  }

  const totals = report?.totals;
  const sum = totals ? totals.input + totals.output : 0;
  const peak = Math.max(1, ...(report?.series ?? []).map((p) => p.input + p.output));
  const learning = report?.sources.learning as { total: number; turns: number } | undefined;

  return (
    <div className="usage-page">
      <div className="usage-tools">
        <div role="group" aria-label={t('usage.period')} className="usage-chips">
          {PERIODS.map((value) => (
            <button
              key={value}
              type="button"
              className={value === period ? 'usage-chip on' : 'usage-chip'}
              aria-pressed={value === period}
              onClick={() => setPeriod(value)}
            >
              {t(`usage.periods.${value}`)}
            </button>
          ))}
        </div>
        <label className="usage-group">
          <span>{t('usage.groupBy')}</span>
          <select value={group} onChange={(event) => setGroup(event.target.value as Group)}>
            {GROUPS.map((value) => (
              <option key={value} value={value}>
                {t(`usage.groups.${value}`)}
              </option>
            ))}
          </select>
        </label>
      </div>

      {failed && (
        <p role="alert" className="err">
          {t('usage.loadFailed')}
        </p>
      )}
      {!report && !failed && <p className="muted">{t('usage.loading')}</p>}

      {report && totals && (
        <>
          <div className="usage-kpis">
            <div className="usage-kpi">
              <span className="usage-label">{t('usage.kpi.total')}</span>
              <strong>{number(sum, locale)}</strong>
              {report.delta_pct !== null && (
                <small className="muted">
                  {report.delta_pct === 0
                    ? t('usage.delta.same')
                    : t(report.delta_pct > 0 ? 'usage.delta.up' : 'usage.delta.down', {
                        value: percent(Math.abs(report.delta_pct), locale),
                      })}
                </small>
              )}
            </div>
            <div className="usage-kpi">
              <span className="usage-label">{t('usage.kpi.input')}</span>
              <strong>{number(totals.input, locale)}</strong>
            </div>
            <div className="usage-kpi">
              <span className="usage-label">{t('usage.kpi.output')}</span>
              <strong>{number(totals.output, locale)}</strong>
            </div>
            <div className="usage-kpi">
              <span className="usage-label">{t('usage.kpi.turns')}</span>
              <strong>{number(totals.turns, locale)}</strong>
            </div>
            <div className="usage-kpi">
              <span className="usage-label">{t('usage.kpi.average')}</span>
              <strong>{number(totals.turns ? sum / totals.turns : 0, locale)}</strong>
            </div>
          </div>

          <section aria-label={t('usage.daily')}>
            <h3>{t('usage.daily')}</h3>
            {report.series.length === 0 ? (
              <p className="muted">{t('usage.dailyEmpty')}</p>
            ) : (
              <ol className="usage-bars">
                {report.series.map((point) => {
                  const value = point.input + point.output;
                  return (
                    <li key={point.day} title={`${dayLabel(point.day)}: ${number(value, locale)}`}>
                      <span
                        className="usage-bar"
                        style={{ height: `${Math.max(3, (value * 100) / peak)}%` }}
                        role="img"
                        aria-label={`${dayLabel(point.day)}: ${number(value, locale)}`}
                      />
                      <small>{dayLabel(point.day)}</small>
                    </li>
                  );
                })}
              </ol>
            )}
          </section>

          <section aria-label={t('usage.table')}>
            <h3>{t('usage.table')}</h3>
            {report.rows.length === 0 ? (
              <p className="muted">{t('usage.empty')}</p>
            ) : (
              <table className="usage-table">
                <thead>
                  <tr>
                    <th scope="col">{t('usage.col.name')}</th>
                    <th scope="col">{t('usage.col.input')}</th>
                    <th scope="col">{t('usage.col.output')}</th>
                    <th scope="col">{t('usage.col.turns')}</th>
                  </tr>
                </thead>
                <tbody>
                  {report.rows.map((row) => (
                    <tr key={row.key}>
                      <th scope="row">
                        {name(row)}
                        {row.estimated && <small className="usage-est"> {t('usage.estimatedBadge')}</small>}
                      </th>
                      <td>{number(row.input, locale)}</td>
                      <td>{number(row.output, locale)}</td>
                      <td>{number(row.turns, locale)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>

          <div className="usage-notes muted">
            {totals.estimated && <p>{t('usage.estimatedNote')}</p>}
            {learning && learning.total > 0 && (
              <p>{t('usage.learning', { tokens: number(learning.total, locale), runs: learning.turns })}</p>
            )}
            {report.truncated && <p>{t('usage.truncated')}</p>}
            <p>{t('usage.missing')}</p>
            <p>{t('usage.noMoney')}</p>
          </div>
        </>
      )}
    </div>
  );
}
