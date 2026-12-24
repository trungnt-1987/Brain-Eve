// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The bell's filter (v0.0.3 Đợt 2, 2E, N9 to N12), as in ma_nguon-mau: "Nên báo" / "Không cần
// báo" under each notice, and the "Bộ lọc" panel (the mode of each of the 13 groups, the rules
// of single kinds, recent changes with "Hoàn tác" and the last seven days). Both the bell and
// Settings › Thông báo show the same panel.
import { ThumbsDown, ThumbsUp, X } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { PageNote } from '../../shell/phone/PhoneBar';
import { PhoneFold } from '../../ui/phoneKit';
import { usePhone } from '../../ui/usePhone';
import type { InboxItem } from '../tasks/api';
import {
  getPolicy,
  MODES,
  type NoticeGroup,
  type NoticeMode,
  type NotifyPolicy,
  type PolicyChange,
  removeRule,
  sendFeedback,
  setGroupMode,
  undoChange,
} from './api';
import './i18n';
import './notify.css';

/** Sending "Nên báo" / "Không cần báo" for one notice, and what Eve changed because of it. */
export function useFeedback(item: InboxItem, onChanged?: (item: InboxItem) => void) {
  const { t } = useTranslation();
  const [value, setValue] = useState(item.feedback ?? null);
  const [changes, setChanges] = useState<PolicyChange[]>([]);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);

  async function press(next: 'needed' | 'not_needed') {
    setBusy(true);
    try {
      const result = await sendFeedback(item.id, next);
      setValue(result.item.feedback ?? null);
      setChanges(result.changes);
      setNote(result.changes.length ? '' : result.item.feedback ? t('notify.feedback.thanks') : '');
      onChanged?.(result.item);
    } catch (err) {
      setNote(t('notify.feedback.failed', { message: (err as Error).message }));
    } finally {
      setBusy(false);
    }
  }

  async function undo(change: PolicyChange) {
    try {
      await undoChange(change.id);
      setChanges((list) => list.filter((c) => c.id !== change.id));
      setNote(t('notify.feedback.undone'));
    } catch (err) {
      setNote(t('notify.feedback.failed', { message: (err as Error).message }));
    }
  }

  return { value, changes, note, busy, press, undo };
}

/** What the feedback did, in one line with "Hoàn tác". */
export function FeedbackNote({ changes, note, undo }: Pick<ReturnType<typeof useFeedback>, 'changes' | 'note' | 'undo'>) {
  const { t } = useTranslation();
  return (
    <span className="nt-fb-note" role="status">
      {changes.map((c) => (
        <span key={c.id} className="nt-fb-change">
          {c.text}{' '}
          <button type="button" className="nt-link" onClick={() => void undo(c)}>
            {t('notify.feedback.undo')}
          </button>
        </span>
      ))}
      {note}
    </span>
  );
}

/** "Nên báo" / "Không cần báo" under a notice. What Eve changed because of it is said in one
 * line with "Hoàn tác". */
export function FeedbackButtons({ item, onChanged }: { item: InboxItem; onChanged?: (item: InboxItem) => void }) {
  const { t } = useTranslation();
  const { value, changes, note, busy, press, undo } = useFeedback(item, onChanged);
  return (
    <div className="nt-fb" role="group" aria-label={`${t('notify.feedback.label')} ${item.title}`}>
      <button
        type="button"
        className="nt-fb-btn"
        aria-pressed={value === 'needed'}
        disabled={busy}
        onClick={() => void press('needed')}
      >
        <ThumbsUp aria-hidden="true" />
        {t('notify.feedback.needed')}
      </button>
      <button
        type="button"
        className="nt-fb-btn"
        aria-pressed={value === 'not_needed'}
        disabled={busy}
        onClick={() => void press('not_needed')}
      >
        <ThumbsDown aria-hidden="true" />
        {t('notify.feedback.notNeeded')}
      </button>
      <FeedbackNote changes={changes} note={note} undo={undo} />
    </div>
  );
}

function when(at: number): string {
  const d = new Date(at * 1000);
  return `${String(d.getDate()).padStart(2, '0')}/${String(d.getMonth() + 1).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

/** The "Bộ lọc" panel. ``compact``: inside the bell box (no seven-day table). */
export function FilterPanel({ compact = false }: { compact?: boolean }) {
  const { t } = useTranslation();
  const [policy, setPolicy] = useState<NotifyPolicy | null>(null);
  const [failed, setFailed] = useState(false);
  const [error, setError] = useState('');
  const phone = usePhone();

  const load = useCallback(() => {
    getPolicy()
      .then((p) => {
        setPolicy(p);
        setFailed(false);
      })
      .catch(() => setFailed(true));
  }, []);

  useEffect(load, [load]);

  async function act(work: () => Promise<NotifyPolicy>) {
    try {
      setPolicy(await work());
      setError('');
    } catch (err) {
      setError(t('notify.filter.saveFailed', { message: (err as Error).message }));
    }
  }

  const groupName = (g: string) => t(`notify.groups.${g}`, { defaultValue: g });

  if (failed) {
    return (
      <p className="error" role="alert">
        {t('notify.filter.failed')}
      </p>
    );
  }
  if (!policy) return null;
  const groups = (
    <ul className="nt-filter-groups">
      {policy.groups.map((g) => (
        <li key={g.group}>
          <label htmlFor={`nt-mode-${g.group}`}>
            <b>{groupName(g.group)}</b>
            {(g.set_by === 'eve' || g.dropped > 0) && (
              <small>
                {g.set_by === 'eve' ? t('notify.filter.byEve') : ''}
                {g.set_by === 'eve' && g.dropped > 0 ? ' · ' : ''}
                {g.dropped > 0 ? t('notify.filter.dropped', { count: g.dropped }) : ''}
              </small>
            )}
          </label>
          <select
            id={`nt-mode-${g.group}`}
            value={g.mode}
            aria-label={t('notify.filter.mode', { group: groupName(g.group) })}
            onChange={(e) => void act(() => setGroupMode(g.group as NoticeGroup, e.target.value as NoticeMode))}
          >
            {MODES.map((m) => (
              <option key={m} value={m}>
                {t(`notify.modes.${m}`)}
              </option>
            ))}
          </select>
        </li>
      ))}
    </ul>
  );
  const rules = policy.rules.length === 0 ? (
    <p className="set-hint">{t('notify.filter.noRules')}</p>
  ) : (
    <ul className="nt-filter-rules">
      {policy.rules.map((r) => (
        <li key={`${r.group}|${r.sig}`}>
          <span className={`nt-rule nt-rule-${r.rule}`}>{t(`notify.filter.${r.rule}`)}</span>
          <span className="nt-rule-label">
            {r.label}
            <small>{groupName(r.group)}</small>
          </span>
          <button
            type="button"
            className="icon-btn"
            aria-label={t('notify.filter.remove', { label: r.label })}
            title={t('notify.filter.remove', { label: r.label })}
            onClick={() => void act(() => removeRule(r))}
          >
            <X aria-hidden="true" />
          </button>
        </li>
      ))}
    </ul>
  );
  const changes = policy.changes.length === 0 ? (
    <p className="set-hint">{t('notify.filter.noChanges')}</p>
  ) : (
    <ul className="nt-filter-changes">
      {policy.changes.slice(0, compact ? 5 : 20).map((c) => (
        <li key={c.id}>
          <span>
            {c.text}
            <small>
              {t(`notify.filter.by.${c.set_by}`, { defaultValue: c.set_by })} · {when(c.at)}
              {c.reason ? ` · ${c.reason}` : ''}
            </small>
          </span>
          {c.undone ? (
            <small className="nt-undone">{t('notify.filter.undone')}</small>
          ) : (
            <button type="button" className="secondary nt-undo" onClick={() => void act(() => undoChange(c.id))}>
              {t('notify.filter.undo')}
            </button>
          )}
        </li>
      ))}
    </ul>
  );
  const stats = (
    <div className="nt-routes-wrap">
      <table className="nt-stats" aria-labelledby="nt-stats-title">
        <thead>
          <tr>
            <th scope="col">{t('notify.filter.statDay')}</th>
            <th scope="col">{t('notify.filter.statLoud')}</th>
            <th scope="col">{t('notify.filter.statQuiet')}</th>
            <th scope="col">{t('notify.filter.statDrop')}</th>
            <th scope="col">{t('notify.filter.statPush')}</th>
            <th scope="col">{t('notify.filter.statHeld')}</th>
            <th scope="col">{t('notify.filter.statDigest')}</th>
          </tr>
        </thead>
        <tbody>
          {policy.stats.map((d) => (
            <tr key={d.day}>
              <th scope="row">{d.day.slice(8, 10) + '/' + d.day.slice(5, 7)}</th>
              <td>{d.loud}</td>
              <td>{d.quiet}</td>
              <td>{d.drop}</td>
              <td>{d.push}</td>
              <td>{d.held}</td>
              <td>{d.digest}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
  const problem = error && (
    <p className="error" role="alert">
      {error}
    </p>
  );
  if (phone && !compact) {
    // Settings on a phone (v0.1.29): one row per group, the rest behind rows that open a sheet.
    return (
      <>
        <PageNote text={t('notify.filter.intro')}>{null}</PageNote>
        <h3 className="ph-h">{t('notify.filter.groups')}</h3>
        {groups}
        {problem}
        <h3 className="ph-h">{t('notify.filter.more')}</h3>
        <ul className="ph-list set-list">
          <PhoneFold title={t('notify.filter.rules')} value={policy.rules.length}>
            <div className="nt-ph-fold">
              {rules}
              {problem}
            </div>
          </PhoneFold>
          <PhoneFold title={t('notify.filter.changes')} value={policy.changes.length}>
            <div className="nt-ph-fold">
              {changes}
              {problem}
            </div>
          </PhoneFold>
          <PhoneFold title={t('notify.filter.stats')}>
            <span id="nt-stats-title" className="visually-hidden">
              {t('notify.filter.stats')}
            </span>
            <div className="nt-ph-fold">{stats}</div>
          </PhoneFold>
        </ul>
      </>
    );
  }
  return (
    <div className={compact ? 'nt-filter compact' : 'nt-filter'}>
      <p className="set-hint">{t('notify.filter.intro')}</p>
      <h4 className="nt-filter-h">{t('notify.filter.groups')}</h4>
      {groups}
      {problem}
      <h4 className="nt-filter-h">{t('notify.filter.rules')}</h4>
      {rules}
      <h4 className="nt-filter-h">{t('notify.filter.changes')}</h4>
      {changes}
      {!compact && (
        <>
          <h4 className="nt-filter-h" id="nt-stats-title">
            {t('notify.filter.stats')}
          </h4>
          {stats}
        </>
      )}
    </div>
  );
}
