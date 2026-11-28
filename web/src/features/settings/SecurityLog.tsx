// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Nhật ký bảo mật" (round 12 S5): the audit trail of the last 90 days, read-only, filtered by
// kind and result, 50 events at a time, and the same rows as a CSV file. Every value from
// the log is shown as text (React escapes it); nothing in it is a link.
import { Download, ShieldCheck, ShieldX } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { formatDateTime } from '../../ui/datetime';
import { useDisplay } from '../../ui/display';
import {
  downloadSecurityLog,
  getSecurityLog,
  LOG_CATEGORIES,
  LOG_DAYS,
  type LogCategory,
  type LogEntry,
  type LogFilter,
  type LogOutcome,
} from './settingsApi';
import './i18n';

/** Short "key: value" text of an event's details (already redacted by the server). */
function detailText(details: Record<string, unknown> | null): string {
  if (!details) return '';
  return Object.entries(details)
    .filter(([, value]) => value !== null && value !== undefined && value !== '')
    .map(([key, value]) => `${key}: ${typeof value === 'object' ? JSON.stringify(value) : String(value)}`)
    .join(' · ')
    .slice(0, 300);
}

export function SecurityLog() {
  const { t, i18n } = useTranslation();
  useDisplay();
  const id = useId();
  const [filter, setFilter] = useState<LogFilter>({ days: 90, category: null, outcome: null });
  const [entries, setEntries] = useState<LogEntry[] | null>(null);
  const [next, setNext] = useState<number | null>(null);
  const [failed, setFailed] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [csvFailed, setCsvFailed] = useState(false);
  const asked = useRef(0);

  useEffect(() => {
    const ticket = ++asked.current;
    getSecurityLog(filter)
      .then((page) => {
        if (ticket !== asked.current) return; // a newer filter is on its way
        setEntries(page.entries);
        setNext(page.next_before);
      })
      .catch(() => {
        if (ticket === asked.current) setFailed(true);
      });
  }, [filter]);

  /** A new filter starts the list again from the newest event. */
  function choose(wanted: LogFilter) {
    setEntries(null);
    setNext(null);
    setFailed(false);
    setFilter(wanted);
  }

  async function more() {
    if (next === null) return;
    const ticket = asked.current;
    setLoadingMore(true);
    try {
      const page = await getSecurityLog(filter, next);
      if (ticket !== asked.current) return;
      setEntries((old) => [...(old ?? []), ...page.entries]);
      setNext(page.next_before);
    } catch {
      setFailed(true);
    } finally {
      setLoadingMore(false);
    }
  }

  async function csv() {
    setCsvFailed(false);
    try {
      await downloadSecurityLog(filter);
    } catch {
      setCsvFailed(true);
    }
  }

  const label = (action: string) => {
    const key = `settings.log.actions.${action.replace(/\./g, '_')}`;
    return i18n.exists(key) ? t(key) : action;
  };

  return (
    <section className="panel acct-sec log-sec" aria-labelledby={`${id}-t`}>
      <h2 id={`${id}-t`}>{t('settings.log.title')}</h2>
      <p className="muted">{t('settings.log.lead')}</p>
      <div className="log-filters">
        <label>
          {t('settings.log.days')}
          <select value={filter.days} onChange={(e) => choose({ ...filter, days: Number(e.target.value) })}>
            {LOG_DAYS.map((days) => (
              <option key={days} value={days}>
                {t('settings.log.daysN', { count: days })}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t('settings.log.kind')}
          <select
            value={filter.category ?? ''}
            onChange={(e) => choose({ ...filter, category: (e.target.value || null) as LogCategory | null })}
          >
            <option value="">{t('settings.log.all')}</option>
            {LOG_CATEGORIES.map((category) => (
              <option key={category} value={category}>
                {t(`settings.log.category.${category}`)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t('settings.log.result')}
          <select
            value={filter.outcome ?? ''}
            onChange={(e) => choose({ ...filter, outcome: (e.target.value || null) as LogOutcome | null })}
          >
            <option value="">{t('settings.log.all')}</option>
            <option value="ok">{t('settings.log.outcome.ok')}</option>
            <option value="denied">{t('settings.log.outcome.denied')}</option>
          </select>
        </label>
        <button type="button" className="btn-soft log-csv" onClick={() => void csv()}>
          <Download aria-hidden="true" />
          {t('settings.log.csv')}
        </button>
      </div>
      {csvFailed && (
        <p className="error" role="alert">
          {t('settings.log.csvFailed')}
        </p>
      )}
      {entries === null && !failed && (
        <p className="muted" role="status">
          {t('settings.log.loading')}
        </p>
      )}
      {failed && (
        <p className="error" role="alert">
          {t('settings.log.error')}
        </p>
      )}
      {entries && entries.length === 0 && <p className="muted">{t('settings.log.empty')}</p>}
      {entries && entries.length > 0 && (
        <ol className="log-list" aria-label={t('settings.log.title')}>
          {entries.map((entry) => {
            const Icon = entry.ok ? ShieldCheck : ShieldX;
            const details = detailText(entry.details);
            return (
              <li key={entry.id} className={entry.ok ? 'log-row' : 'log-row bad'}>
                <Icon className="log-icon" aria-hidden="true" />
                <div className="log-main">
                  <span className="log-what">
                    <b>{label(entry.action)}</b>
                    <span className="log-outcome">{t(`settings.log.outcome.${entry.ok ? 'ok' : 'denied'}`)}</span>
                    <span className="log-cat">{t(`settings.log.category.${entry.category}`)}</span>
                  </span>
                  <span className="log-meta">
                    <time dateTime={entry.ts}>{formatDateTime(entry.ts)}</time>
                    {(entry.actor ?? entry.target) && (
                      <span>
                        {t('settings.log.who')}: {entry.actor ?? entry.target}
                      </span>
                    )}
                    {entry.ip && (
                      <span>
                        {t('settings.log.where')}: {entry.ip}
                      </span>
                    )}
                    {entry.brain_id && (
                      <span>
                        {t('settings.log.brain')}: {entry.brain ?? entry.brain_id}
                      </span>
                    )}
                  </span>
                  {details && <span className="log-details">{details}</span>}
                  {entry.action !== label(entry.action) && <code className="log-code">{entry.action}</code>}
                </div>
              </li>
            );
          })}
        </ol>
      )}
      {next !== null && entries && (
        <div className="acct-actions">
          <button type="button" className="btn-soft" disabled={loadingMore} onClick={() => void more()}>
            {t('settings.log.more')}
          </button>
        </div>
      )}
    </section>
  );
}
