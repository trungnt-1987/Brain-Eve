// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Tự học (M9 PR8b, round 11): what Eve learned by itself and the changes it proposes.
// H1: a summary line and three tabs; "Chờ duyệt" opens first while proposals wait.
// Links: ?tab=review|memories|lessons|activity, ?proposal=<id> (from a notice, H8).
// M12 (owner, 02/12): the on/off switch sits on the summary line, after the state, with a green
// dot while learning is on and a red one while it is off (it was "Tạm dừng tự học" in Hoạt động).
import { Sparkles } from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';

import {
  getStatus,
  listMemories,
  listProposals,
  patchSettings,
  type LearnedMemory,
  type LearningSettings,
  type LearningStatus,
  type Proposal,
} from '../../learningApi';
import { PageNote } from '../../shell/phone/PhoneBar';
import { Said } from '../../ui/Sheet';
import { formatDateTime } from '../../ui/datetime';
import { PhoneItem, PhoneSwitch, PhoneTabs, PhoneWarn } from '../../ui/phoneKit';
import { usePhone } from '../../ui/usePhone';
import '../tasks/i18n';
import { UndoToasts, useUndo } from '../tasks/UndoToasts';
import { GovernancePanel } from '../improvement/GovernancePanel';
import { ActivityTab } from './ActivityTab';
import { LessonsTab } from './L2Panels';
import './i18n';
import './learning.css';
import { MemoriesTab } from './MemoriesTab';
import { isPending, ReviewTab } from './ReviewTab';
import { keepSelectedTabInView } from '../../ui/tabs';

type Tab = 'review' | 'memories' | 'lessons' | 'activity' | 'improve';
const TABS: Tab[] = ['review', 'memories', 'lessons', 'activity', 'improve'];

function Summary({
  status,
  kept,
  onSettings,
}: {
  status: LearningStatus;
  kept: number;
  onSettings: (settings: LearningSettings) => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  // "paused" is this Brain's switch; "off" is the server's setting, which the switch cannot change.
  const state = !status.enabled ? 'off' : status.paused ? 'paused' : 'on';

  async function flip(on: boolean) {
    setSaving(true);
    setFailed(null);
    try {
      onSettings(await patchSettings({ paused: !on }));
    } catch (err) {
      setFailed(t('learn.activity.failed', { message: err instanceof Error ? err.message : String(err) }));
    } finally {
      setSaving(false);
    }
  }

  if (phone) {
    const last = status.last_run_at ? t('learn.phone.last', { when: formatDateTime(status.last_run_at) }) : t('learn.summary.never');
    return (
      <>
        <ul className="ph-list lrn-ph-top">
          <PhoneItem
            mark={<Sparkles className={state === 'on' ? undefined : 'quiet'} aria-hidden="true" />}
            title={t(`learn.phone.${state}`)}
            sub={`${last} · ${t('learn.summary.kept', { count: kept })}`}
            right={
              <PhoneSwitch
                label={t('learn.summary.switch')}
                checked={status.enabled && !status.paused}
                disabled={saving || !status.enabled}
                onChange={(on) => void flip(on)}
              />
            }
          />
        </ul>
        {state === 'off' && <PhoneWarn text={t('learn.phone.offShort')}>{t('learn.activity.offHint')}</PhoneWarn>}
        {!status.vault_is_git && <PhoneWarn text={t('learn.phone.noGit')}>{t('learn.summary.noGit')}</PhoneWarn>}
        {failed && (
          <Said>
            <p className="error" role="alert">
              {failed}
            </p>
          </Said>
        )}
        <PageNote text={t('learn.summary.switchHint')}>{null}</PageNote>
      </>
    );
  }

  return (
    <div className="lrn-summary">
      <div className="lrn-summary-row">
        <p>
          <span className={`lrn-state lrn-state-${state}`}>{t(`learn.summary.${state}`)}</span>
          <span>
            {status.last_run_at
              ? t('learn.summary.lastRun', { when: formatDateTime(status.last_run_at) })
              : t('learn.summary.never')}
          </span>
          <span>{t('learn.summary.kept', { count: kept })}</span>
          {/* UI-037 (v0.1.10): Eve has run but kept nothing; say so, so it does not read as a fault. */}
          {status.last_run_at && kept === 0 && <span className="lrn-none-yet">{t('learn.summary.keptNoneYet')}</span>}
        </p>
        <label className="lrn-onoff" title={t('learn.summary.switchHint')}>
          <span className="switch">
            <input
              type="checkbox"
              role="switch"
              checked={status.enabled && !status.paused}
              disabled={saving || !status.enabled}
              aria-describedby="lrn-onoff-hint"
              onChange={(e) => void flip(e.target.checked)}
            />
            <span aria-hidden="true" />
          </span>
          {t('learn.summary.switch')}
        </label>
      </div>
      <p id="lrn-onoff-hint" className="lrn-meta">
        {status.enabled ? t('learn.summary.switchHint') : t('learn.activity.offHint')}
      </p>
      {failed && (
        <p className="lrn-note lrn-note-bad" role="alert">
          {failed}
        </p>
      )}
      {!status.vault_is_git && <p className="lrn-warn">{t('learn.summary.noGit')}</p>}
    </div>
  );
}

export function LearningPage() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const [status, setStatus] = useState<LearningStatus | null>(null);
  const [memories, setMemories] = useState<LearnedMemory[] | null>(null);
  const [proposals, setProposals] = useState<Proposal[] | null>(null);
  const [failed, setFailed] = useState(false);
  // Chosen once, when the page opens: a tab does not jump away when the last proposal is handled.
  const [firstTab, setFirstTab] = useState<Tab>('memories');
  const undo = useUndo();
  const phone = usePhone();

  useEffect(() => {
    let active = true;
    Promise.all([getStatus(), listMemories(), listProposals()])
      .then(([s, m, p]) => {
        if (!active) return;
        setStatus(s);
        setMemories(m);
        setProposals(p);
        setFirstTab(p.some(isPending) ? 'review' : 'memories');
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
    };
  }, []);

  const pending = useMemo(() => (proposals ?? []).filter(isPending), [proposals]);
  const asked = params.get('tab') as Tab | null;
  const focus = params.get('proposal');
  const memoryParam = params.get('memory');
  const initialMemory = memoryParam && /^\d{1,12}$/.test(memoryParam) ? Number(memoryParam) : null;
  const tab: Tab =
    asked && TABS.includes(asked)
      ? asked
      : initialMemory !== null
        ? 'memories'
        : focus
          ? 'review'
          : firstTab;

  function show(next: Tab) {
    const p = new URLSearchParams(params);
    p.set('tab', next);
    p.delete('proposal');
    p.delete('memory');
    setParams(p, { replace: true });
  }

  const changed = useCallback((next: Proposal) => {
    setProposals((list) => {
      const rows = list ?? [];
      return rows.some((p) => p.id === next.id) ? rows.map((p) => (p.id === next.id ? next : p)) : [next, ...rows];
    });
  }, []);

  const adopt = useCallback((next: LearningSettings) => {
    setStatus((s) =>
      s && {
        ...s,
        paused: next.paused,
        idle_minutes: next.idle_minutes,
        min_confidence: next.min_confidence,
        max_per_run: next.max_per_run,
      },
    );
  }, []);

  if (failed) {
    return (
      <section className="lrn-page panel">
        <p className="error" role="alert">
          {t('learn.loadFailed')}
        </p>
      </section>
    );
  }
  if (!status || !memories || !proposals) {
    return <section className="lrn-page panel" aria-busy="true" />;
  }

  const id = (name: Tab) => `lrn-tab-${name}`;
  const content = (
    <>
      {tab === 'review' && <ReviewTab proposals={proposals} focus={focus} onChange={changed} />}
      {tab === 'memories' && (
        <MemoriesTab memories={memories} setMemories={setMemories} undo={undo} initial={initialMemory} />
      )}
      {tab === 'lessons' && <LessonsTab />}
      {tab === 'activity' && <ActivityTab status={status} onSettings={adopt} />}
      {tab === 'improve' && <GovernancePanel />}
    </>
  );
  if (phone) {
    return (
      <section className="page lrn-ph">
        <Summary status={status} kept={memories.length} onSettings={adopt} />
        <PhoneTabs
          label={t('learn.tabs.label')}
          value={tab}
          onChange={show}
          tabs={TABS.map((name) => ({
            id: name,
            label: t(`learn.tabs.${name}`),
            count: name === 'review' ? pending.length : name === 'memories' ? memories.length : null,
            alert: name === 'review',
          }))}
        />
        {content}
        <UndoToasts undo={undo} />
      </section>
    );
  }
  return (
    <section className="lrn-page panel" aria-labelledby="lrn-page-title">
      <h2 className="visually-hidden" id="lrn-page-title">
        {t('nav.learning')}
      </h2>
      <Summary status={status} kept={memories.length} onSettings={adopt} />
      <div
        className="tabs"
        role="tablist"
        aria-label={t('learn.tabs.label')}
        // On a phone the open tab slides fully into view, also when opened from a link (UI-038).
        ref={(bar) => keepSelectedTabInView(bar)}
      >
        {TABS.map((name) => (
          <button
            key={name}
            type="button"
            role="tab"
            id={id(name)}
            aria-selected={tab === name}
            aria-controls="lrn-tabpanel"
            className={tab === name ? 'on' : undefined}
            onClick={() => show(name)}
          >
            {t(`learn.tabs.${name}`)}
            {name === 'review' && pending.length > 0 && <span className="lrn-tab-count">{pending.length}</span>}
            {name === 'memories' && <span className="tk-count"> {memories.length}</span>}
          </button>
        ))}
      </div>
      <div id="lrn-tabpanel" role="tabpanel" aria-labelledby={id(tab)}>
        {content}
      </div>
      <UndoToasts undo={undo} />
    </section>
  );
}
