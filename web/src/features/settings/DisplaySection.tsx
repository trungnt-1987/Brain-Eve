// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Settings › Display (M9.2, answers of 27/11/2026): one setting per row, the control on the
// right, in two groups. Colour mode, its schedule and the font size stay in this browser;
// palette, language, date format, clock and time zone are saved on the server for every
// device. Each row says which, and shows "Saved" or the error after a change (D1).
// Since M9 PR9 it is one section of the Settings frame (SettingsPage), at /settings/display.
import { Clock, Monitor, Moon, Sun } from 'lucide-react';
import { type ReactNode, useEffect, useId, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { DateFormat, Palette } from '../../api';
import { LANGUAGES, type Language } from '../../i18n';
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
} from '../../ui/datetime';
import { changeDisplay, PALETTES, useDisplay } from '../../ui/display';
import { PhoneChoice } from '../../ui/phoneKit';
import { FONT_SIZES, type FontSize, type Theme, THEMES, useFontSize, useSchedule, useTheme } from '../../ui/theme';
import { usePhone } from '../../ui/usePhone';
import { ListSelect, Row, Rows, Segmented, type Status, useRowStatus } from './parts';

const LANGUAGE_NAMES: Record<Language, string> = { vi: 'Tiếng Việt', en: 'English' };
const THEME_ICONS: Record<Theme, ReactNode> = {
  light: <Sun aria-hidden="true" />,
  dark: <Moon aria-hidden="true" />,
  system: <Monitor aria-hidden="true" />,
  schedule: <Clock aria-hidden="true" />,
};

export function DisplaySection() {
  const { t } = useTranslation();
  return (
    <>
      <section className="panel set-display" aria-labelledby="set-display">
        <h2 className="page-title" id="set-display">
          {t('settings.display')}
        </h2>
        <h3 className="set-group">{t('settings.groups.look')}</h3>
        <Rows>
          <ThemeRow />
          <PaletteRow />
          <FontRow />
        </Rows>
        <h3 className="set-group">{t('settings.groups.region')}</h3>
        <Rows>
          <LanguageRow />
          <DateRow />
          <ClockRow />
          <ZoneRow />
        </Rows>
        <h3 className="set-group">{t('settings.groups.brain')}</h3>
        <Rows>
          <GraphRow />
        </Rows>
      </section>
    </>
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
  const { i18n } = useTranslation();
  return async (patch: Parameters<typeof changeDisplay>[0]) => {
    // Said in the language of that moment: the change may be the language itself.
    try {
      await changeDisplay(patch);
      setStatus({ ok: true, text: i18n.t('settings.saved') });
    } catch {
      setStatus({ ok: false, text: i18n.t('settings.saveFailed') });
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
  const phone = usePhone();
  const swatch = (key: Palette) => (
    <span className={`pal-sw pal-sw-${key}`} aria-hidden="true">
      <i />
      <i />
      <i />
    </span>
  );
  if (phone) {
    return (
      <Row label={t('settings.palette.label')} hint={t('settings.palette.hint')} where="server" status={status} labelId={`${id}-l`}>
        <PhoneChoice<Palette>
          labelId={`${id}-l`}
          value={value}
          options={PALETTES.map((key) => ({ value: key, label: t(`settings.palette.names.${key}`), mark: swatch(key) }))}
          onChange={(next) => void change({ palette: next })}
          note={t('settings.palette.hint')}
          shown={
            <>
              {swatch(value)} {t(`settings.palette.names.${value}`)}
            </>
          }
        />
      </Row>
    );
  }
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
            {swatch(key)}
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
      <ListSelect<DateFormat>
        labelId={`${id}-l`}
        value={value}
        options={DATE_FORMATS.map((key) => ({
          value: key,
          label: formatDate(now, { ...options, dateFormat: key }),
          detail: t(`settings.date.formats.${key}`),
        }))}
        onChange={(next) => void change({ date_format: next })}
      />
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

/** The Second Brain graph on or off, for every device (as ma_nguon-mau's "Đồ thị não"). */
function GraphRow() {
  const { t } = useTranslation();
  const id = useId();
  const display = useDisplay();
  const [status, setStatus] = useRowStatus();
  const change = useServerChange(setStatus);
  const value = display.prefs.graph === false ? 'off' : 'on';
  return (
    <Row label={t('settings.graph.label')} hint={t('settings.graph.hint')} where="server" status={status} labelId={`${id}-l`}>
      <Segmented<'on' | 'off'>
        name="graph"
        labelId={`${id}-l`}
        value={value}
        options={[
          { value: 'on', label: t('settings.graph.on') },
          { value: 'off', label: t('settings.graph.off') },
        ]}
        onChange={(next) => void change({ graph: next === 'on' ? null : false })}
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
      // On a phone the row names the place; the whole "(UTC+07:00) …" is in the list of its sheet.
      fold={chosen || server ? (chosen || server || '').replace(/_/g, ' ') : t('settings.zone.serverUnknown')}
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
