// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Nhật ký bảo mật" (round 12 S5): the audit trail of the last 90 days, read-only, filtered by
// kind and result. Two lines per event; the 10 newest are shown, "Xem thêm" opens up to 30
// (Trung 28/11) and anything older is in the CSV file. Every value from the log is shown as
// text (React escapes it); nothing in it is a link.
import { ChevronDown, ChevronUp, Download, ShieldCheck, ShieldX } from 'lucide-react';
import { Fragment, useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { formatDateTime } from '../../ui/datetime';
import { useDisplay } from '../../ui/display';
import {
  downloadSecurityLog,
  getSecurityLog,
  LOG_CATEGORIES,
  LOG_DAYS,
  LOG_PAGE_MAX,
  type LogCategory,
  type LogEntry,
  type LogFilter,
  type LogOutcome,
} from './settingsApi';
import './i18n';

/** Events shown before "Xem thêm". */
const LOG_FIRST = 10;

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
  const [older, setOlder] = useState(false);
  const [open, setOpen] = useState(false);
  const [failed, setFailed] = useState(false);
  const [csvFailed, setCsvFailed] = useState(false);
  const asked = useRef(0);

  useEffect(() => {
    const ticket = ++asked.current;
    getSecurityLog(filter)
      .then((page) => {
        if (ticket !== asked.current) return; // a newer filter is on its way
        setEntries(page.entries.slice(0, LOG_PAGE_MAX));
        setOlder(page.next_before !== null);
      })
      .catch(() => {
        if (ticket === asked.current) setFailed(true);
      });
  }, [filter]);

  /** A new filter starts the list again from the newest event. */
  function choose(wanted: LogFilter) {
    setEntries(null);
    setOlder(false);
    setOpen(false);
    setFailed(false);
    setFilter(wanted);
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

  const shown = entries ? (open ? entries : entries.slice(0, LOG_FIRST)) : [];
  const listId = `${id}-list`;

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
        <ol id={listId} className="log-list" aria-label={t('settings.log.title')}>
          {shown.map((entry) => {
            const Icon = entry.ok ? ShieldCheck : ShieldX;
            const who = entry.actor ?? entry.target;
            const where = entry.brain_id ? (entry.brain ?? entry.brain_id) : null;
            // [label, value]; on a phone the labels are only read out, so the values fit.
            const facts = (
              [
                [t('settings.log.who'), who],
                [t('settings.log.where'), entry.ip],
                [t('settings.log.brain'), where],
                ['', detailText(entry.details)],
              ] as const
            ).filter((fact): fact is readonly [string, string] => Boolean(fact[1]));
            const factText = facts.map(([key, value]) => (key ? `${key}: ${value}` : value)).join(' · ');
            const name = label(entry.action);
            return (
              <li key={entry.id} className={entry.ok ? 'log-row' : 'log-row bad'}>
                <Icon className="log-icon" aria-hidden="true" />
                <div className="log-main">
                  <span className="log-what">
                    <b title={name !== entry.action ? entry.action : undefined}>{name}</b>
                    <span className="log-outcome">{t(`settings.log.outcome.${entry.ok ? 'ok' : 'denied'}`)}</span>
                    <span className="log-cat">{t(`settings.log.category.${entry.category}`)}</span>
                  </span>
                  <time dateTime={entry.ts}>{formatDateTime(entry.ts)}</time>
                  {facts.length > 0 && (
                    <span className="log-meta" title={factText}>
                      {facts.map(([key, value], n) => (
                        <Fragment key={n}>
                          {n > 0 && ' · '}
                          {key && <span className="log-k">{key}: </span>}
                          {value}
                        </Fragment>
                      ))}
                    </span>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      )}
      {entries && entries.length > LOG_FIRST && (
        <div className="log-foot">
          <button
            type="button"
            className="btn-soft"
            aria-expanded={open}
            aria-controls={listId}
            onClick={() => setOpen((value) => !value)}
          >
            {open ? <ChevronUp aria-hidden="true" /> : <ChevronDown aria-hidden="true" />}
            {open ? t('settings.log.less') : t('settings.log.moreN', { count: entries.length - LOG_FIRST })}
          </button>
          {open && older && <p className="muted">{t('settings.log.older', { count: LOG_PAGE_MAX })}</p>}
        </div>
      )}
    </section>
  );
}
