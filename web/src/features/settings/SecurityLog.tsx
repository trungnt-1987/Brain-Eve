// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Nhật ký bảo mật" (round 12 S5): the audit trail of the last 90 days, read-only, filtered by
// kind and result, and by default only the events that matter for security (Trung 28/11).
// Two lines per event; the 10 newest are shown, "Xem thêm" opens up to 30 and anything older
// is in the CSV file. A sign-in from a new kind of device stands out. Every value from the log
// is shown as text (React escapes it); nothing in it is a link.
import { ChevronDown, ChevronUp, Download, ShieldAlert, ShieldCheck, ShieldX } from 'lucide-react';
import { Fragment, useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { TFunction } from 'i18next';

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
import { deviceName } from './DeviceList';
import { PageIntro } from '../../ui/PageIntro';
import './i18n';

/** Events shown before "Xem thêm". */
const LOG_FIRST = 10;

/** Detail keys shown in other words: the device as "Chrome trên Windows", the flags as labels. */
const WORDED_KEYS = new Set(['browser', 'os', 'kind', 'new_device', 'with_code', 'device_ip', 'signed_in', 'reason']);

/** Flags said as a few words when true and left out when false ("this device is locked"). */
const FLAG_KEYS = new Set(['client_locked', 'account_locked', 'pin_disabled', 'session_ended']);
/** Keys whose values are code words of the server ("password", "client"): shown in words. */
const VALUE_KEYS = new Set(['by', 'scope']);

/** One detail value as the page says it: yes/no, a code word in words, or the value itself. */
function valueText(key: string, value: unknown, t: TFunction): string {
  if (typeof value === 'boolean') return t(`settings.log.detailValues.${value ? 'yes' : 'no'}`);
  if (typeof value === 'string' && VALUE_KEYS.has(key)) {
    return t(`settings.log.detailValues.${value}`, { defaultValue: value });
  }
  return typeof value === 'object' ? JSON.stringify(value) : String(value);
}

/** Short text of an event's details (already redacted by the server): the device in words,
 * then "label: value" for the rest, in the language of the page (QA1-004, QA7-015). */
function detailText(details: Record<string, unknown> | null, t: TFunction): string {
  if (!details) return '';
  const text = (value: unknown) => (typeof value === 'string' && value ? value : null);
  const parts: string[] = [];
  if (details.browser || details.os) {
    parts.push(deviceName({ browser: text(details.browser), os: text(details.os) }, t));
  }
  // The device a sixth sign-in signed out: its own address and when it had signed in.
  const deviceIp = text(details.device_ip);
  if (deviceIp) parts.push(t('settings.log.deviceIp', { ip: deviceIp }));
  const signedIn = text(details.signed_in);
  if (signedIn && !Number.isNaN(Date.parse(signedIn))) {
    parts.push(t('settings.log.signedIn', { when: formatDateTime(signedIn) }));
  }
  if (details.reason === 'code_needed') parts.push(t('settings.log.codeNeeded'));
  for (const [key, value] of Object.entries(details)) {
    if (WORDED_KEYS.has(key) || value === null || value === undefined || value === '') continue;
    // Rows written before v0.1.28 hid this yes/no as if it were a secret: nothing to show.
    if (key === 'generated_password' && typeof value !== 'boolean') continue;
    if (FLAG_KEYS.has(key)) {
      if (value === true) parts.push(t(`settings.log.detailFlags.${key}`));
      continue;
    }
    const word = t(`settings.log.detailKeys.${key}`, { defaultValue: key });
    parts.push(`${word}: ${valueText(key, value, t)}`);
  }
  if (details.with_code === true) parts.push(t('settings.log.withCode'));
  return parts.join(' · ').slice(0, 300);
}

/** A successful sign-in from a browser and system not seen in the last 90 days. */
const newDevice = (entry: LogEntry) => entry.ok && entry.action === 'auth.login' && entry.details?.new_device === true;

export function SecurityLog() {
  const { t, i18n } = useTranslation();
  useDisplay();
  const id = useId();
  const [filter, setFilter] = useState<LogFilter>({ days: 90, category: null, outcome: null, important: true });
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

  const label = (entry: LogEntry) => {
    if (newDevice(entry)) return t('settings.log.actions.auth_login_new_device');
    const key = `settings.log.actions.${entry.action.replace(/\./g, '_')}`;
    return i18n.exists(key) ? t(key) : entry.action;
  };

  const shown = entries ? (open ? entries : entries.slice(0, LOG_FIRST)) : [];
  const listId = `${id}-list`;

  return (
    <section className="panel acct-sec log-sec" aria-labelledby={`${id}-t`}>
      <h3 id={`${id}-t`}>{t('settings.log.title')}</h3>
      <PageIntro text={t('settings.log.lead')} more={t('settings.log.leadMore')} />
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
        <label className="log-only">
          <input
            type="checkbox"
            checked={filter.important}
            onChange={(e) => choose({ ...filter, important: e.target.checked })}
          />
          {t('settings.log.important')}
        </label>
        <button type="button" className="secondary log-csv" onClick={() => void csv()}>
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
            const fresh = newDevice(entry);
            const Icon = fresh ? ShieldAlert : entry.ok ? ShieldCheck : ShieldX;
            // Without an actor (a failed sign-in, a key Eve saved by itself) the target is
            // what the event is about, never "who did it" (QA7-015).
            const about = entry.actor ? null : entry.target;
            const where = entry.brain_id ? (entry.brain ?? entry.brain_id) : null;
            // [label, value]; on a phone the labels are only read out, so the values fit.
            const facts = (
              [
                [t('settings.log.who'), entry.actor],
                [t('settings.log.about'), about],
                [t('settings.log.where'), entry.ip],
                [t('settings.log.brain'), where],
                ['', detailText(entry.details, t)],
              ] as const
            ).filter((fact): fact is readonly [string, string] => Boolean(fact[1]));
            const factText = facts.map(([key, value]) => (key ? `${key}: ${value}` : value)).join(' · ');
            const name = label(entry);
            return (
              <li key={entry.id} className={fresh ? 'log-row warn' : entry.ok ? 'log-row' : 'log-row bad'}>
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
            className="secondary"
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
