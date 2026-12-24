// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The learning loop on the Hoạt động tab (v0.0.3 Đợt 5, H20 as in ma_nguon-mau): how Eve saves
// (Tự ghi / Đề xuất / Chạy thử), the switches per kind, "Dừng", "Hoàn tác lần học gần nhất",
// the figures line, the learning commits and the diary by day with what was blocked.
import { confirm } from '../../ui/confirm';
import { CircleStop, Undo2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  LEARN_KINDS,
  READY_KINDS,
  getLog,
  getMetrics,
  listCommits,
  stopLearning,
  undoLastRun,
  type LearnCommit,
  type LearnMode,
  type LearningSettings,
  type LogDay,
  type Metrics,
  type SettingsChange,
} from '../../learningApi';
import { formatDateTime } from '../../ui/datetime';
import { PhoneFold, PhoneItem, PhoneSelect, PhoneSwitch } from '../../ui/phoneKit';
import { usePhone } from '../../ui/usePhone';

const MODES: LearnMode[] = ['auto', 'suggest', 'dry_run'];

function reasonKey(reason: string): string {
  return reason.startsWith('secret:') ? 'secret' : reason;
}

interface LoopProps {
  settings: LearningSettings;
  running: boolean;
  saving: boolean;
  onChange: (change: SettingsChange) => void;
  onNote: (note: { ok: boolean; text: string }) => void;
  onUndone: () => void;
}

/** Mode, switches per kind, threshold, Stop and "Hoàn tác lần học gần nhất". */
export function LoopCard({ settings, running, saving, onChange, onNote, onUndone }: LoopProps) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [busy, setBusy] = useState(false);

  async function stop() {
    setBusy(true);
    try {
      const out = await stopLearning();
      onNote({ ok: true, text: out.stopped ? t('learn.activity.stopped') : t('learn.activity.notRunning') });
    } catch (err) {
      onNote({ ok: false, text: t('learn.activity.failed', { message: err instanceof Error ? err.message : String(err) }) });
    } finally {
      setBusy(false);
    }
  }

  async function undoLast() {
    if (!(await confirm({ body: t('learn.activity.undoLastConfirm'), tone: 'danger' }))) return;
    setBusy(true);
    try {
      const out = await undoLastRun();
      const parts = [t('learn.activity.undoLastDone', { count: out.undone.length })];
      if (out.kept.length) parts.push(t('learn.activity.undoLastKept', { count: out.kept.length }));
      onNote({ ok: true, text: parts.join(' ') });
      onUndone();
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      onNote({
        ok: false,
        text: /no learning run/i.test(message)
          ? t('learn.activity.undoLastNone')
          : t('learn.activity.failed', { message }),
      });
    } finally {
      setBusy(false);
    }
  }

  if (phone) {
    const on = READY_KINDS.filter((kind) => settings.kinds[kind]);
    return (
      <>
        <PhoneSelect
          title={t('learn.phone.mode')}
          value={settings.mode}
          disabled={saving}
          onChange={(mode) => onChange({ mode })}
          options={MODES.map((mode) => ({ value: mode, label: t(`learn.activity.modes.${mode}`), sub: t(`learn.activity.modeHints.${mode}`) }))}
        />
        <PhoneFold title={t('learn.phone.what')} value={on.map((kind) => t(`learn.activity.kindNames.${kind}`)).join(', ') || t('learn.phone.empty')}>
          <ul className="ph-list">
            {LEARN_KINDS.map((kind) => {
              const ready = READY_KINDS.includes(kind);
              const name = t(`learn.activity.kindNames.${kind}`);
              return (
                <PhoneItem
                  key={kind}
                  title={name}
                  sub={!ready ? t('learn.activity.kindLater') : !['memory', 'wiki'].includes(kind) ? t('learn.activity.kindProposals') : undefined}
                  right={
                    <PhoneSwitch
                      label={name}
                      checked={ready ? settings.kinds[kind] : false}
                      disabled={saving || !ready}
                      onChange={(next) => onChange({ kinds: { [kind]: next } })}
                    />
                  }
                />
              );
            })}
          </ul>
          <p className="sheet-note">{t('learn.activity.minTurns', { count: settings.min_turns })}</p>
        </PhoneFold>
        {running && <PhoneItem icon={CircleStop} title={t('learn.activity.stopHint')} onOpen={busy ? undefined : () => void stop()} />}
        <PhoneItem icon={Undo2} title={t('learn.activity.undoLast')} onOpen={busy ? undefined : () => void undoLast()} />
      </>
    );
  }

  return (
    <section className="lrn-card" aria-labelledby="lrn-loop-title">
      <div className="lrn-card-head">
        <h3 id="lrn-loop-title">{t('learn.activity.mode')}</h3>
        <div className="lrn-loop-actions">
          <button type="button" className="secondary" disabled={busy || !running} title={t('learn.activity.stopHint')} onClick={() => void stop()}>
            {t('learn.activity.stop')}
          </button>
          <button type="button" className="secondary" disabled={busy} onClick={() => void undoLast()}>
            {t('learn.activity.undoLast')}
          </button>
        </div>
      </div>
      <div className="lrn-modes" role="radiogroup" aria-labelledby="lrn-loop-title">
        {MODES.map((mode) => (
          <label key={mode} className={settings.mode === mode ? 'lrn-mode lrn-mode-on' : 'lrn-mode'}>
            <input
              type="radio"
              name="lrn-mode"
              value={mode}
              checked={settings.mode === mode}
              disabled={saving}
              onChange={() => onChange({ mode })}
            />
            <span className="lrn-mode-name">{t(`learn.activity.modes.${mode}`)}</span>
            <small className="lrn-meta">{t(`learn.activity.modeHints.${mode}`)}</small>
          </label>
        ))}
      </div>
      <fieldset className="lrn-kinds">
        <legend>{t('learn.activity.kinds')}</legend>
        {LEARN_KINDS.map((kind) => {
          const ready = READY_KINDS.includes(kind);
          return (
            <label key={kind} className="lrn-kind">
              <input
                type="checkbox"
                checked={ready ? settings.kinds[kind] : false}
                disabled={saving || !ready}
                onChange={(e) => onChange({ kinds: { [kind]: e.target.checked } })}
              />
              <span>{t(`learn.activity.kindNames.${kind}`)}</span>
              {!ready && <small className="lrn-meta">{t('learn.activity.kindLater')}</small>}
              {ready && !['memory', 'wiki'].includes(kind) && (
                <small className="lrn-meta">{t('learn.activity.kindProposals')}</small>
              )}
            </label>
          );
        })}
      </fieldset>
      <p className="lrn-meta">{t('learn.activity.minTurns', { count: settings.min_turns })}</p>
    </section>
  );
}

/** "Chỉ số": memories, wiki pages, tokens, learning commits. */
export function FiguresLine({ metrics }: { metrics: Metrics }) {
  const { t, i18n } = useTranslation();
  const phone = usePhone();
  // The interface language's separators (UI-036): "3.868" in Vietnamese, "3,868" in English.
  const num = (n: number) => new Intl.NumberFormat(i18n.language).format(n);
  const items: [string, string][] = [
    [t('learn.activity.figureMemories'), String(metrics.memories)],
    [t('learn.activity.figureWiki'), String(metrics.wiki)],
    [
      t('learn.activity.figureTokens'),
      `${num(metrics.tokens)} (${t('learn.activity.figureTokensToday', { count: metrics.tokens_today })})`,
    ],
    [t('learn.activity.figureCommits'), String(metrics.commits)],
  ];
  if (phone) {
    return (
      <div className="ph-kv lrn-kv" role="group" aria-label={t('learn.activity.figures')}>
        <div>
          <b>{num(metrics.memories)}</b>
          <span>{t('learn.activity.figureMemories')}</span>
        </div>
        <div>
          <b>{num(metrics.wiki)}</b>
          <span>{t('learn.activity.figureWiki')}</span>
        </div>
        <div>
          <b>{num(metrics.commits)}</b>
          <span>{t('learn.phone.writes')}</span>
        </div>
      </div>
    );
  }
  return (
    <dl className="lrn-figures" aria-label={t('learn.activity.figures')}>
      {items.map(([name, value]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function DayEntry({ day }: { day: LogDay }) {
  const { t } = useTranslation();
  const blocked = Object.entries(day.blocked).filter(([, n]) => n > 0);
  return (
    <li className="lrn-day">
      <div className="lrn-day-head">
        <strong>{day.day}</strong>
        <span className="lrn-meta">{t('learn.activity.logRuns', { count: day.runs })}</span>
        {day.proposed > 0 && <span className="lrn-meta">{t('learn.activity.logProposed', { count: day.proposed })}</span>}
        {day.errors > 0 && <span className="lrn-meta lrn-log-error">{t('learn.activity.logErrors', { count: day.errors })}</span>}
      </div>
      {day.written.length > 0 && (
        <p>
          <span className="lrn-day-label">{t('learn.activity.logWritten')}:</span> {day.written.join(' · ')}
        </p>
      )}
      {day.tried.length > 0 && (
        <p>
          <span className="lrn-day-label">{t('learn.activity.logTried')}:</span> {day.tried.join(' · ')}
        </p>
      )}
      {blocked.length > 0 && (
        <p className="lrn-day-blocked">
          <span className="lrn-day-label">{t('learn.activity.logBlocked')}:</span>{' '}
          {blocked
            .map(([reason, n]) => `${t(`learn.activity.reasons.${reasonKey(reason)}`, { defaultValue: reason })} (${n})`)
            .join(' · ')}
        </p>
      )}
    </li>
  );
}

/** The diary by day and the list of learning commits. */
export function DiaryCards({ version }: { version: number }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [days, setDays] = useState<LogDay[] | null>(null);
  const [commits, setCommits] = useState<LearnCommit[] | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([getLog(14).catch(() => [] as LogDay[]), listCommits(30).catch(() => [] as LearnCommit[])]).then(
      ([d, c]) => {
        if (!active) return;
        setDays(d);
        setCommits(c);
      },
    );
    return () => {
      active = false;
    };
  }, [version]);

  const dayList =
    days &&
    (days.length === 0 ? (
      <p className="lrn-empty">{t('learn.activity.noLog')}</p>
    ) : (
      <ul className="lrn-days">
        {days.map((day) => (
          <DayEntry key={day.day} day={day} />
        ))}
      </ul>
    ));
  const commitList =
    commits &&
    (commits.length === 0 ? (
      <p className="lrn-empty">{t('learn.activity.noCommits')}</p>
    ) : (
      <ul className="lrn-commits">
        {commits.map((c) => (
          <li key={c.commit}>
            <code>{c.commit.slice(0, 8)}</code> <span className="lrn-meta">{formatDateTime(c.at)}</span>{' '}
            {c.titles.join(' · ')}
          </li>
        ))}
      </ul>
    ));
  if (phone) {
    return (
      <>
        <PhoneFold title={t('learn.activity.log')} value={days?.length || undefined}>
          <div className="sheet-text">{dayList}</div>
        </PhoneFold>
        <PhoneFold title={t('learn.activity.commits')} value={commits?.length || undefined}>
          <div className="sheet-text">{commitList}</div>
        </PhoneFold>
      </>
    );
  }

  return (
    <>
      <section className="lrn-card" aria-labelledby="lrn-log-title">
        <div className="lrn-card-head">
          <h3 id="lrn-log-title">{t('learn.activity.log')}</h3>
        </div>
        {dayList}
      </section>
      <details className="lrn-tech">
        <summary>{t('learn.activity.commits')}</summary>
        {commitList}
      </details>
    </>
  );
}

/** Loads the figures; reloads when ``version`` changes. */
export function useMetrics(version: number): Metrics | null {
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  useEffect(() => {
    let active = true;
    getMetrics()
      .then((m) => {
        if (active) setMetrics(m);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [version]);
  return metrics;
}
