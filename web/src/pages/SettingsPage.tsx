// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Settings › Display (M9.2, answers of 27/11/2026): one setting per row, the control on the
// right, in two groups. Colour mode, its schedule and the font size stay in this browser;
// palette, language, date format, clock and time zone are saved on the server for every
// device. Each row says which, and shows "Saved" or the error after a change (D1).
// Settings › Thông báo (M9 PR8a) follows, from features/notify. Other blocks of Settings and
// the page frame come with PR9 (thread M9.1).
import { Clock, Monitor, Moon, Sun } from 'lucide-react';
import { type ReactNode, useEffect, useId, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { DateFormat, Palette } from '../api';
import { NotifySettings } from '../features/notify/NotifySettings';
import { LANGUAGES, type Language } from '../i18n';
import {
  COMMON_ZONES,
  DATE_FORMATS,
  type DateTimeOptions,
  formatDate,
  formatLongDate,
  formatTime,
  knownZones,
  offsetLabel,
  usableZone,
} from '../ui/datetime';
import { changeDisplay, PALETTES, useDisplay } from '../ui/display';
import { FONT_SIZES, type FontSize, type Theme, THEMES, useFontSize, useSchedule, useTheme } from '../ui/theme';
import './settings.css';

type Status = { ok: boolean; text: string } | null;

const LANGUAGE_NAMES: Record<Language, string> = { vi: 'Tiếng Việt', en: 'English' };
const THEME_ICONS: Record<Theme, ReactNode> = {
  light: <Sun aria-hidden="true" />,
  dark: <Moon aria-hidden="true" />,
  system: <Monitor aria-hidden="true" />,
  schedule: <Clock aria-hidden="true" />,
};

/** "Saved" for a moment after a change, or the error until the next change. */
function useRowStatus(): [Status, (status: Status) => void] {
  const [status, setStatus] = useState<Status>(null);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const show = (next: Status) => {
    window.clearTimeout(timer.current);
    setStatus(next);
    if (next?.ok) timer.current = window.setTimeout(() => setStatus(null), 2000);
  };
  return [status, show];
}

function Row({
  label,
  hint,
  where,
  status,
  children,
  labelId,
  extra,
}: {
  label: string;
  hint?: ReactNode;
  where: 'browser' | 'server';
  status: Status;
  children: ReactNode;
  labelId: string;
  extra?: ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <div className="set-row">
      <div className="set-label">
        <span className="set-name">
          <span id={labelId}>{label}</span>
          <span className={`set-where set-where-${where}`}>{t(`settings.where.${where}`)}</span>
        </span>
        {hint && <span className="set-hint">{hint}</span>}
      </div>
      <div className="set-control">
        {children}
        <span className={status && !status.ok ? 'set-status bad' : 'set-status'} role="status">
          {status?.text ?? ''}
        </span>
      </div>
      {extra}
    </div>
  );
}

/** Native radios drawn as one joined button bar: arrow keys and screen readers just work. */
function Segmented<T extends string>({
  name,
  labelId,
  value,
  options,
  onChange,
}: {
  name: string;
  labelId: string;
  value: T;
  options: { value: T; label: string; icon?: ReactNode }[];
  onChange: (value: T) => void;
}) {
  return (
    <div className="seg" role="radiogroup" aria-labelledby={labelId}>
      {options.map((o) => (
        <label key={o.value} className={o.value === value ? 'seg-item on' : 'seg-item'}>
          <input
            type="radio"
            name={name}
            value={o.value}
            checked={o.value === value}
            onChange={() => onChange(o.value)}
          />
          {o.icon}
          <span>{o.label}</span>
        </label>
      ))}
    </div>
  );
}

export function SettingsPage() {
  const { t } = useTranslation();
  return (
    <div className="page">
      <section className="panel set-display" aria-labelledby="set-display">
        <h2 className="page-title" id="set-display">
          {t('settings.display')}
        </h2>
        <h3 className="set-group">{t('settings.groups.look')}</h3>
        <div className="set-rows">
          <ThemeRow />
          <PaletteRow />
          <FontRow />
        </div>
        <h3 className="set-group">{t('settings.groups.region')}</h3>
        <div className="set-rows">
          <LanguageRow />
          <DateRow />
          <ClockRow />
          <ZoneRow />
        </div>
      </section>
      <NotifySettings />
    </div>
  );
}

function ThemeRow() {
  const { t } = useTranslation();
  const id = useId();
  const [theme, setTheme] = useTheme();
  const [schedule, setSchedule] = useSchedule();
  const [status, setStatus] = useRowStatus();
  const saved = () => setStatus({ ok: true, text: t('settings.saved') });
  return (
    <Row
      label={t('settings.theme.label')}
      hint={t(`settings.theme.hint.${theme}`)}
      where="browser"
      status={status}
      labelId={`${id}-l`}
      extra={
        theme === 'schedule' && (
          <div className="set-sub">
            <label>
              {t('settings.theme.lightFrom')}
              <input
                type="time"
                required
                value={schedule.light}
                onChange={(e) => {
                  if (!e.target.value) return;
                  setSchedule({ ...schedule, light: e.target.value });
                  saved();
                }}
              />
            </label>
            <label>
              {t('settings.theme.darkFrom')}
              <input
                type="time"
                required
                value={schedule.dark}
                onChange={(e) => {
                  if (!e.target.value) return;
                  setSchedule({ ...schedule, dark: e.target.value });
                  saved();
                }}
              />
            </label>
          </div>
        )
      }
    >
      <Segmented<Theme>
        name="theme"
        labelId={`${id}-l`}
        value={theme}
        options={THEMES.map((key) => ({ value: key, label: t(`shell.themes.${key}`), icon: THEME_ICONS[key] }))}
        onChange={(next) => {
          setTheme(next);
          saved();
        }}
      />
    </Row>
  );
}

/** Ask the server, show the result in the row. The change is already on screen. */
function useServerChange(setStatus: (status: Status) => void) {
  const { t } = useTranslation();
  return async (patch: Parameters<typeof changeDisplay>[0]) => {
    try {
      await changeDisplay(patch);
      setStatus({ ok: true, text: t('settings.saved') });
    } catch {
      setStatus({ ok: false, text: t('settings.saveFailed') });
    }
  };
}

function PaletteRow() {
  const { t } = useTranslation();
  const id = useId();
  const display = useDisplay();
  const [status, setStatus] = useRowStatus();
  const change = useServerChange(setStatus);
  const value: Palette = display.prefs.palette ?? 'eve';
  return (
    <Row
      label={t('settings.palette.label')}
      hint={t('settings.palette.hint')}
      where="server"
      status={status}
      labelId={`${id}-l`}
    >
      <div className="pal-list" role="radiogroup" aria-labelledby={`${id}-l`}>
        {PALETTES.map((key) => (
          <label key={key} className={key === value ? 'pal-card on' : 'pal-card'}>
            <input
              type="radio"
              name="palette"
              value={key}
              checked={key === value}
              onChange={() => void change({ palette: key })}
            />
            <span className={`pal-sw pal-sw-${key}`} aria-hidden="true">
              <i />
              <i />
              <i />
            </span>
            <span>{t(`settings.palette.names.${key}`)}</span>
          </label>
        ))}
      </div>
    </Row>
  );
}

function FontRow() {
  const { t } = useTranslation();
  const id = useId();
  const [size, setSize] = useFontSize();
  const [status, setStatus] = useRowStatus();
  return (
    <Row
      label={t('settings.font.label')}
      hint={t('settings.font.hint')}
      where="browser"
      status={status}
      labelId={`${id}-l`}
    >
      <Segmented<FontSize>
        name="font-size"
        labelId={`${id}-l`}
        value={size}
        options={FONT_SIZES.map((key) => ({ value: key, label: t(`settings.font.sizes.${key}`) }))}
        onChange={(next) => {
          setSize(next);
          setStatus({ ok: true, text: t('settings.saved') });
        }}
      />
    </Row>
  );
}

function LanguageRow() {
  const { t, i18n } = useTranslation();
  const id = useId();
  const [status, setStatus] = useRowStatus();
  const change = useServerChange(setStatus);
  return (
    <Row
      label={t('settings.language.label')}
      hint={t('settings.language.hint')}
      where="server"
      status={status}
      labelId={`${id}-l`}
    >
      <Segmented<Language>
        name="language"
        labelId={`${id}-l`}
        value={(LANGUAGES as readonly string[]).includes(i18n.language) ? (i18n.language as Language) : 'vi'}
        options={LANGUAGES.map((key) => ({ value: key, label: LANGUAGE_NAMES[key] }))}
        onChange={(next) => void change({ language: next })}
      />
    </Row>
  );
}

/** The format options in force, with one field replaced: for the examples in each row. */
function useExample(): DateTimeOptions {
  const { i18n } = useTranslation();
  const display = useDisplay();
  return {
    dateFormat: display.prefs.date_format ?? 'dmy',
    hour12: display.prefs.hour12 ?? false,
    timeZone: usableZone(display.prefs.timezone ?? display.serverTimezone ?? undefined),
    locale: i18n.language === 'en' ? 'en-GB' : 'vi-VN',
  };
}

function DateRow() {
  const { t } = useTranslation();
  const id = useId();
  const display = useDisplay();
  const options = useExample();
  const [status, setStatus] = useRowStatus();
  const change = useServerChange(setStatus);
  const now = new Date();
  const value: DateFormat = display.prefs.date_format ?? 'dmy';
  return (
    <Row
      label={t('settings.date.label')}
      hint={t('settings.date.example', { when: formatDate(now, options) })}
      where="server"
      status={status}
      labelId={`${id}-l`}
    >
      <select
        aria-labelledby={`${id}-l`}
        value={value}
        onChange={(e) => void change({ date_format: e.target.value as DateFormat })}
      >
        {DATE_FORMATS.map((key) => (
          <option key={key} value={key}>
            {`${formatDate(now, { ...options, dateFormat: key })} · ${t(`settings.date.formats.${key}`)}`}
          </option>
        ))}
      </select>
    </Row>
  );
}

function ClockRow() {
  const { t } = useTranslation();
  const id = useId();
  const display = useDisplay();
  const options = useExample();
  const [status, setStatus] = useRowStatus();
  const change = useServerChange(setStatus);
  const now = new Date();
  const value = display.prefs.hour12 ? '12' : '24';
  return (
    <Row
      label={t('settings.clock.label')}
      hint={t('settings.date.example', { when: formatTime(now, options) })}
      where="server"
      status={status}
      labelId={`${id}-l`}
    >
      <Segmented<'24' | '12'>
        name="clock"
        labelId={`${id}-l`}
        value={value}
        options={[
          { value: '24', label: t('settings.clock.h24') },
          { value: '12', label: t('settings.clock.h12') },
        ]}
        onChange={(next) => void change({ hour12: next === '12' })}
      />
    </Row>
  );
}

function ZoneRow() {
  const { t } = useTranslation();
  const id = useId();
  const display = useDisplay();
  const options = useExample();
  const [status, setStatus] = useRowStatus();
  const change = useServerChange(setStatus);
  const zones = useMemo(() => knownZones(), []);
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 30_000);
    return () => window.clearInterval(timer);
  }, []);
  const chosen = display.prefs.timezone;
  const server = display.serverTimezone;
  const label = (zone: string) => `(${offsetLabel(zone, now)}) ${zone.replace(/_/g, ' ')}`;
  const common = COMMON_ZONES.filter((z) => zones.includes(z) || z === 'UTC');
  // A saved zone this browser does not list still shows as chosen.
  const extra = chosen && !zones.includes(chosen) ? [chosen] : [];
  return (
    <Row
      label={t('settings.zone.label')}
      hint={
        <>
          {t('settings.zone.now', { when: `${formatTime(now, options)} · ${formatLongDate(now, options)}` })}
          <br />
          {t('settings.zone.hint')}
        </>
      }
      where="server"
      status={status}
      labelId={`${id}-l`}
    >
      <select
        className="set-zone"
        aria-labelledby={`${id}-l`}
        value={chosen ?? ''}
        onChange={(e) => void change({ timezone: e.target.value || null })}
      >
        <option value="">
          {server ? t('settings.zone.server', { zone: label(server) }) : t('settings.zone.serverUnknown')}
        </option>
        <optgroup label={t('settings.zone.common')}>
          {[...extra, ...common].map((z) => (
            <option key={`c-${z}`} value={z}>
              {label(z)}
            </option>
          ))}
        </optgroup>
        <optgroup label={t('settings.zone.all')}>
          {zones
            .filter((z) => !(common as readonly string[]).includes(z))
            .map((z) => (
              <option key={z} value={z}>
                {label(z)}
              </option>
            ))}
        </optgroup>
      </select>
    </Row>
  );
}
