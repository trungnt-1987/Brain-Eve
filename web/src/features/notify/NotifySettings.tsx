// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Settings › Thông báo (round 11, T4, T5 and T8; 2E): the filter of the bell (the level of each of
// the 13 groups, rules, changes and seven days), for each kind of notice two switches (the phone,
// the messaging channels), the phone's daily budget and digest, this device's Web Push, and how long read and
// archived notices stay. Saved on the server for the account, so every Brain and every device
// follows the same choices. Each change is saved at once and says "Đã lưu" or why not.
import { Bell } from 'lucide-react';
import { type RefObject, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useInRouterContext, useLocation } from 'react-router';

import { inDesktop } from '../../desktop/bridge';
import { pushTest } from '../tasks/api';
import { PageNote } from '../../shell/phone/PhoneBar';
import { PhoneFold, PhoneItem } from '../../ui/phoneKit';
import { usePhone } from '../../ui/usePhone';
import { RowBox, Rows } from '../settings/parts';
import { disablePush, enablePush, type PushState, pushState } from '../tasks/push';
import { CATEGORIES, type Category, changeNotify, getNotify, type NotifyChange, type NotifyPrefs, SHOWN_WAYS, type Way } from './api';
import { FilterPanel } from './filter';
import '../tasks/i18n';
import './i18n';
import { CategoryIcon } from './kinds';
import './notify.css';

const READ_DAYS = [30, 60, 90, 180, 365, 0];
const ARCHIVED_DAYS = [7, 14, 30, 90, 365, 0];
const PUSH_DAILY = [3, 5, 8, 12, 20, 50, 0];

type Status = { ok: boolean; text: string } | null;

function useStatus(): [Status, (next: Status) => void] {
  const [status, setStatus] = useState<Status>(null);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  return [
    status,
    (next) => {
      window.clearTimeout(timer.current);
      setStatus(next);
      if (next?.ok) timer.current = window.setTimeout(() => setStatus(null), 2000);
    },
  ];
}

function choices(list: number[], current: number): number[] {
  return list.includes(current) ? list : [...list.filter((d) => d !== 0), current, 0].sort((a, b) => (a || 1e9) - (b || 1e9));
}

export function NotifySettings() {
  const { t } = useTranslation();
  // Settings can be drawn on its own (tests of Display); links need the app's router.
  const inRouter = useInRouterContext();
  const [prefs, setPrefs] = useState<NotifyPrefs | null>(null);
  const [failed, setFailed] = useState(false);
  const [routeStatus, setRouteStatus] = useStatus();
  const [keepStatus, setKeepStatus] = useStatus();
  const [phoneStatus, setPhoneStatus] = useStatus();
  const sectionRef = useRef<HTMLElement>(null);
  const phoneUi = usePhone();

  useEffect(() => {
    let active = true;
    getNotify()
      .then((p) => active && setPrefs(p))
      .catch(() => active && setFailed(true));
    return () => {
      active = false;
    };
  }, []);

  async function save(change: NotifyChange, optimistic: NotifyPrefs, show: (s: Status) => void) {
    const before = prefs;
    setPrefs(optimistic);
    try {
      setPrefs(await changeNotify(change));
      show({ ok: true, text: t('notify.settings.saved') });
    } catch (err) {
      setPrefs(before);
      show({ ok: false, text: t('notify.settings.failed', { message: (err as Error).message }) });
    }
  }

  function flip(category: Category, way: Way) {
    if (!prefs) return;
    const route = { ...prefs.routes[category], [way]: !prefs.routes[category][way] };
    void save({ routes: { [category]: route } }, { ...prefs, routes: { ...prefs.routes, [category]: route } }, setRouteStatus);
  }

  function keep(field: 'read_days' | 'archived_days', days: number) {
    if (!prefs) return;
    void save({ [field]: days }, { ...prefs, [field]: days }, setKeepStatus);
  }

  function phone(change: { push_daily?: number; digest?: boolean; turn_done?: 'long' | 'all' }) {
    if (!prefs) return;
    void save(change, { ...prefs, ...change }, setPhoneStatus);
  }

  /** Where one kind goes, in words: "Chuông, Điện thoại". */
  const ways = (c: Category) =>
    SHOWN_WAYS.filter((w) => prefs?.routes[c][w])
      .map((w) => t(`notify.ways.${w}`))
      .join(', ');
  const dayLabel = (d: number) => (d === 0 ? t('notify.settings.never') : t('notify.settings.days', { count: d }));

  const statusLine = (status: Status) => (
    <span className={status && !status.ok ? 'set-status bad' : 'set-status'} role="status">
      {status?.text ?? ''}
    </span>
  );
  const notes = (
    <ul className="nt-notes">
      <li>{t('notify.settings.bellOff')}</li>
      <li>{t('notify.settings.pushNeeds')}</li>
      <li>
        {t('notify.settings.channelNeeds')}{' '}
        {inRouter && <Link to="/channels">{t('notify.settings.channelsLink')}</Link>}
      </li>
      <li>{t('notify.settings.external')}</li>
    </ul>
  );
  const deviceRows = (prefs: NotifyPrefs) => (
    <>
      {/* Eve for Windows shows its notices through Windows: nothing to turn on. */}
      {!inDesktop() && <PushRow />}
      <RowBox>
        <div className="set-label">
          <span className="set-name">
            <label htmlFor="nt-push-daily">{t('notify.settings.pushDaily')}</label>
          </span>
          <span className="set-hint">{t('notify.settings.pushDailyHint')}</span>
        </div>
        <div className="set-control">
          <select id="nt-push-daily" value={prefs.push_daily} onChange={(e) => phone({ push_daily: Number(e.target.value) })}>
            {(PUSH_DAILY.includes(prefs.push_daily) ? PUSH_DAILY : [...PUSH_DAILY, prefs.push_daily]).map((n) => (
              <option key={n} value={n}>
                {n === 0 ? t('notify.settings.pushDailyNone') : t('notify.settings.pushDailyCount', { count: n })}
              </option>
            ))}
          </select>
        </div>
      </RowBox>
      <RowBox>
        <div className="set-label">
          <span className="set-name" id="nt-digest-name">
            {t('notify.settings.digest')}
          </span>
          <span className="set-hint">{t('notify.settings.digestHint')}</span>
        </div>
        <div className="set-control">
          <input
            id="nt-digest"
            type="checkbox"
            role="switch"
            aria-labelledby="nt-digest-name"
            className="nt-switch"
            checked={prefs.digest}
            onChange={() => phone({ digest: !prefs.digest })}
          />
        </div>
      </RowBox>
      <RowBox>
        <div className="set-label">
          <span className="set-name" id="nt-turn-done-name">
            {t('notify.settings.turnDone')}
          </span>
          <span className="set-hint">{t('notify.settings.turnDoneHint')}</span>
        </div>
        <div className="set-control">
          <input
            id="nt-turn-done"
            type="checkbox"
            role="switch"
            aria-labelledby="nt-turn-done-name"
            className="nt-switch"
            checked={prefs.turn_done === 'all'}
            onChange={() => phone({ turn_done: prefs.turn_done === 'all' ? 'long' : 'all' })}
          />
        </div>
      </RowBox>
    </>
  );
  const keepRows = (prefs: NotifyPrefs) =>
(['read_days', 'archived_days'] as const).map((field) => (
      <RowBox key={field}>
        <div className="set-label">
          <span className="set-name">
            <label htmlFor={`nt-${field}`}>
              {field === 'read_days' ? t('notify.settings.readDays') : t('notify.settings.archivedDays')}
            </label>
          </span>
          {field === 'read_days' && <span className="set-hint">{t('notify.settings.keepHint')}</span>}
        </div>
        <div className="set-control">
          <select id={`nt-${field}`} value={prefs[field]} onChange={(e) => keep(field, Number(e.target.value))}>
            {choices(field === 'read_days' ? READ_DAYS : ARCHIVED_DAYS, prefs[field]).map((d) => (
              <option key={d} value={d}>
                {dayLabel(d)}
              </option>
            ))}
          </select>
        </div>
      </RowBox>
    ));

  if (phoneUi && prefs) {
    // Phone (v0.1.29): this device first, then how loud each group is, then the rest.
    return (
      <section className="panel set-display nt-settings" id="notify" ref={sectionRef} aria-label={t('notify.settings.title')}>
        {inRouter && <ScrollWhenAsked target={sectionRef} ready />}
        <PageNote text={t('notify.settings.intro')}>{null}</PageNote>
        <h3 className="ph-h">{t('notify.settings.phone')}</h3>
        <Rows>{deviceRows(prefs)}</Rows>
        {statusLine(phoneStatus)}
        <FilterPanel />
        <h3 className="ph-h">{t('notify.settings.routes')}</h3>
        <ul className="ph-list set-list">
          {CATEGORIES.map((c) => (
            <PhoneFold key={c} title={t(`notify.categories.${c}`)} value={ways(c) || t('notify.settings.nowhere')}>
              <p className="sheet-note">{t(`notify.hints.${c}`)}</p>
              <ul className="ph-list">
                {SHOWN_WAYS.map((w) => (
                  <PhoneItem
                    key={w}
                    title={t(`notify.ways.${w}`)}
                    sub={t(`notify.waysLong.${w}`)}
                    right={
                      <input
                        type="checkbox"
                        role="switch"
                        className="nt-switch"
                        checked={prefs.routes[c][w]}
                        aria-label={t('notify.settings.switch', { way: t(`notify.ways.${w}`), kind: t(`notify.categories.${c}`) })}
                        onChange={() => flip(c, w)}
                      />
                    }
                  />
                ))}
              </ul>
              {statusLine(routeStatus)}
              {notes}
            </PhoneFold>
          ))}
        </ul>
        <h3 className="ph-h">{t('notify.settings.keep')}</h3>
        <Rows>{keepRows(prefs)}</Rows>
        {statusLine(keepStatus)}
      </section>
    );
  }

  return (
    <section className="panel set-display nt-settings" id="notify" ref={sectionRef} aria-labelledby="set-notify">
      {inRouter && <ScrollWhenAsked target={sectionRef} ready={prefs !== null} />}
      <h2 className="page-title" id="set-notify">
        {t('notify.settings.title')}
      </h2>
      <PageNote text={t('notify.settings.intro')}>
        <p className="set-hint">{t('notify.settings.intro')}</p>
      </PageNote>
      {failed && (
        <p className="error" role="alert">
          {t('notify.settings.loadFailed')}
        </p>
      )}
      {prefs && (
        <>
          <h3 className="set-group">{t('notify.filter.groups')}</h3>
          <FilterPanel />

          <h3 className="set-group" id="nt-routes-title">
            {t('notify.settings.routes')}
          </h3>
          <div className="nt-routes-wrap">
            <table className="nt-routes" aria-labelledby="nt-routes-title">
              <thead>
                <tr>
                  <th scope="col">{t('notify.settings.kind')}</th>
                  {SHOWN_WAYS.map((w) => (
                    <th scope="col" key={w} title={t(`notify.waysLong.${w}`)}>
                      {t(`notify.ways.${w}`)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {CATEGORIES.map((c) => (
                  <tr key={c}>
                    <th scope="row">
                      <CategoryIcon category={c} />
                      <span>
                        <b>{t(`notify.categories.${c}`)}</b>
                        <small>{t(`notify.hints.${c}`)}</small>
                      </span>
                    </th>
                    {SHOWN_WAYS.map((w) => (
                      <td key={w} data-label={t(`notify.ways.${w}`)}>
                        <input
                          type="checkbox"
                          role="switch"
                          className="nt-switch"
                          checked={prefs.routes[c][w]}
                          aria-label={t('notify.settings.switch', { way: t(`notify.ways.${w}`), kind: t(`notify.categories.${c}`) })}
                          onChange={() => flip(c, w)}
                        />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {statusLine(routeStatus)}
          {notes}

          <h3 className="set-group">{t('notify.settings.phone')}</h3>
          <div className="set-rows">
            {deviceRows(prefs)}
          </div>
          {statusLine(phoneStatus)}

          <h3 className="set-group">{t('notify.settings.keep')}</h3>
          <div className="set-rows">
            {keepRows(prefs)}
          </div>
          {statusLine(keepStatus)}
        </>
      )}
    </section>
  );
}

/** The gear of the bell and of the Thông báo page opens Settings at this block (#notify). */
function ScrollWhenAsked({ target, ready }: { target: RefObject<HTMLElement | null>; ready: boolean }) {
  const { hash } = useLocation();
  useEffect(() => {
    if (hash === '#notify' && ready) target.current?.scrollIntoView?.({ block: 'start' });
  }, [hash, ready, target]);
  return null;
}

/** Web Push on this browser (moved here from the Thông báo page, T5). */
function PushRow() {
  const { t } = useTranslation();
  const [push, setPush] = useState<PushState>('off');
  const [note, setNote] = useState<Status>(null);

  useEffect(() => {
    pushState()
      .then(setPush)
      .catch(() => setPush('unsupported'));
  }, []);

  async function toggle() {
    try {
      setPush(push === 'on' ? await disablePush() : await enablePush());
      setNote(null);
    } catch (err) {
      setNote({ ok: false, text: (err as Error).message });
    }
  }

  return (
    <RowBox>
      <div className="set-label">
        <span className="set-name">
          <Bell className="nt-row-icon" aria-hidden="true" /> {t('notify.settings.device')}
        </span>
        <span className="set-hint">{t('notify.settings.deviceHint')}</span>
      </div>
      <div className="set-control">
        {push === 'unsupported' && <span className="set-hint">{t('tasks.push.unsupported')}</span>}
        {push === 'denied' && <span className="set-hint">{t('tasks.push.denied')}</span>}
        {(push === 'on' || push === 'off') && (
          <button type="button" className="secondary" onClick={() => void toggle()}>
            {push === 'on' ? t('tasks.push.disable') : t('tasks.push.enable')}
          </button>
        )}
        {push === 'on' && (
          <button
            type="button"
            className="secondary"
            onClick={() =>
              void pushTest()
                .then((r) => setNote({ ok: true, text: t('tasks.push.sent', { count: r.count }) }))
                .catch((err: Error) => setNote({ ok: false, text: err.message }))
            }
          >
            {t('tasks.push.test')}
          </button>
        )}
        <span className={note && !note.ok ? 'set-status bad' : 'set-status'} role="status">
          {note?.text ?? ''}
        </span>
      </div>
    </RowBox>
  );
}
