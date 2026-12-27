// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Hoạt động" (round 11, H6): three numbers for this Brain (each can go back to the server
// default), the learning log, and the technical details. M12 (owner, 02/12): the on/off switch
// moved to the summary line of the page; the tab is two cards (settings, "Nhật ký học gần
// đây") and the log is a table: time, chat, result.
import type { TFunction } from 'i18next';
import { CircleAlert, CircleCheck, CircleMinus } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import {
  getSettings,
  listRuns,
  patchSettings,
  type LearningSettings,
  type LearningStatus,
  type Run,
  type SettingsChange,
} from '../../learningApi';
import { Said } from '../../ui/Sheet';
import { formatDateTime } from '../../ui/datetime';
import { PhoneFacts, PhoneFold, PhoneItem, PhoneSelect } from '../../ui/phoneKit';
import { useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { EveOneCard } from './EveOneCard';
import { AutoFixCard, CuratorCard, DirectWikiCard, GuidanceCard } from './L2Panels';
import { DiaryCards, FiguresLine, LoopCard, useMetrics } from './LoopPanels';

type Field = 'idle_minutes' | 'min_confidence' | 'max_per_run';

/** Choices of each number; the server accepts any value in its range (eve/learning/routes.py). */
const CHOICES: Record<Field, number[]> = {
  idle_minutes: [5, 10, 15, 30, 60, 120, 240, 720, 1440],
  min_confidence: [0.5, 0.6, 0.7, 0.8, 0.9, 0.95],
  max_per_run: [1, 3, 5, 10, 20],
};

function useLabel() {
  const { t } = useTranslation();
  return (field: Field, value: number) => {
    if (field === 'idle_minutes') {
      return value >= 60 && value % 60 === 0
        ? t('learn.activity.hours', { count: value / 60 })
        : t('learn.activity.minutes', { count: value });
    }
    if (field === 'min_confidence') return `${Math.round(value * 100)}%`;
    return t('learn.activity.items', { count: value });
  };
}

function NumberField({
  field,
  settings,
  disabled,
  onChange,
}: {
  field: Field;
  settings: LearningSettings;
  disabled: boolean;
  onChange: (change: SettingsChange) => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const label = useLabel();
  const names: Record<Field, string> = { idle_minutes: 'idle', min_confidence: 'confidence', max_per_run: 'perRun' };
  const name = names[field];
  const chosen = settings.chosen.includes(field);
  const choices = CHOICES[field].includes(settings[field]) ? CHOICES[field] : [...CHOICES[field], settings[field]];
  const id = `lrn-set-${field}`;
  if (phone) {
    return (
      <PhoneSelect
        title={t(`learn.phone.${name}`)}
        value={chosen ? String(settings[field]) : ''}
        disabled={disabled}
        note={t(`learn.activity.${name}Hint`)}
        onChange={(value) => onChange({ [field]: value === '' ? null : Number(value) })}
        options={[
          { value: '', label: t('learn.activity.byDefault', { value: label(field, settings.defaults[field]) }) },
          ...[...choices].sort((a, b) => a - b).map((value) => ({ value: String(value), label: label(field, value) })),
        ]}
      />
    );
  }
  return (
    <div className="tk-field">
      <label htmlFor={id}>{t(`learn.activity.${name}`)}</label>
      <select
        id={id}
        value={chosen ? String(settings[field]) : ''}
        disabled={disabled}
        aria-describedby={`${id}-hint`}
        onChange={(e) => onChange({ [field]: e.target.value === '' ? null : Number(e.target.value) })}
      >
        <option value="">{t('learn.activity.byDefault', { value: label(field, settings.defaults[field]) })}</option>
        {[...choices]
          .sort((a, b) => a - b)
          .map((value) => (
            <option key={value} value={String(value)}>
              {label(field, value)}
            </option>
          ))}
      </select>
      <small id={`${id}-hint`} className="lrn-meta">
        {t(`learn.activity.${name}Hint`)}
      </small>
    </div>
  );
}

/** Why a run failed, in words; a code without words yet shows as it is. */
function runError(t: TFunction, code: string): string {
  return t(`learn.activity.runErrors.${code}`, { defaultValue: code });
}

function RunRow({ run }: { run: Run }) {
  const { t } = useTranslation();
  const title =
    run.conversation_title === null
      ? t('learn.activity.runGone')
      : run.conversation_title || t('learn.activity.runUntitled');
  return (
    <tr>
      <td className="lrn-log-when">{formatDateTime(run.started_at)}</td>
      <td className="lrn-log-chat">
        {run.conversation_title === null ? (
          <span className="lrn-meta">{title}</span>
        ) : (
          <Link to={`/chat?c=${encodeURIComponent(run.conversation_id)}`} title={t('learn.activity.runOpen')}>
            {title}
          </Link>
        )}
        {run.error && <small className="lrn-log-error">{runError(t, run.error)}</small>}
      </td>
      <td className="lrn-log-result">
        <span className={`lrn-badge lrn-run-${run.status}`}>
          {t(`learn.activity.runStatus.${run.status}`, { defaultValue: run.status })}
        </span>
        {run.written > 0 && <small className="lrn-meta">{t('learn.activity.runWritten', { count: run.written })}</small>}
      </td>
    </tr>
  );
}

/** One line of the learning log on a phone: the chat, when and what came out of it. */
function PhoneRun({ run }: { run: Run }) {
  const { t } = useTranslation();
  const gone = run.conversation_title === null;
  const facts = [formatDateTime(run.started_at), t(`learn.activity.runStatus.${run.status}`, { defaultValue: run.status })];
  if (run.written > 0) facts.push(t('learn.activity.runWritten', { count: run.written }));
  const Icon = run.status === 'error' ? CircleAlert : run.status === 'ok' ? CircleCheck : CircleMinus;
  return (
    <PhoneItem
      mark={<Icon className={run.status === 'error' ? 'err' : run.status === 'ok' ? 'ok' : 'quiet'} aria-hidden="true" />}
      title={gone ? t('learn.activity.runGone') : run.conversation_title || t('learn.activity.runUntitled')}
      sub={run.error ? `${facts.join(' · ')}: ${runError(t, run.error)}` : facts.join(' · ')}
      wrap={Boolean(run.error)}
      to={gone ? undefined : `/chat?c=${encodeURIComponent(run.conversation_id)}`}
      go={!gone}
    />
  );
}

interface Props {
  status: LearningStatus;
  onSettings: (settings: LearningSettings) => void;
}

export function ActivityTab({ status, onSettings }: Props) {
  const { t, i18n } = useTranslation();
  const phone = usePhone();
  const [settings, setSettings] = useState<LearningSettings | null>(null);
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [saving, setSaving] = useState(false);
  const [note, setNote] = useKeptNote<{ ok: boolean; text: string } | null>('learn.activity.note', null);
  const [version, setVersion] = useState(0);
  const metrics = useMetrics(version);

  useEffect(() => {
    let active = true;
    Promise.all([getSettings(), listRuns(20).catch(() => [] as Run[])])
      .then(([s, r]) => {
        if (!active) return;
        setSettings(s);
        setRuns(r);
      })
      .catch(() => {
        if (active) setNote({ ok: false, text: t('learn.loadFailed') });
      });
    return () => {
      active = false;
    };
  }, [t, setNote]);

  async function change(next: SettingsChange) {
    const before = settings;
    setSaving(true);
    setNote(null);
    try {
      const saved = await patchSettings(next);
      setSettings(saved);
      onSettings(saved);
      setNote({ ok: true, text: t('learn.activity.saved') });
    } catch (err) {
      setSettings(before);
      setNote({
        ok: false,
        text: t('learn.activity.failed', { message: err instanceof Error ? err.message : String(err) }),
      });
    } finally {
      setSaving(false);
    }
  }

  const apply = (c: SettingsChange) => void change(c);
  // Said by the page (the server's note is an English line for developers).
  const harness = !status.harness2.vendored
    ? t('learn.activity.harness.missing')
    : status.harness2.license_present
      ? t('learn.activity.harness.ready')
      : t('learn.activity.harness.noLicense');

  if (phone) {
    return (
      <>
        {metrics && <FiguresLine metrics={metrics} />}
        {note && (
          <Said>
            <p className={note.ok ? 'lrn-note' : 'lrn-note lrn-note-bad'} role="status">
              {note.text}
            </p>
          </Said>
        )}
        {settings && (
          <ul className="ph-list">
            <LoopCard
              settings={settings}
              running={(status.running ?? []).length > 0}
              saving={saving}
              onChange={apply}
              onNote={setNote}
              onUndone={() => setVersion((v) => v + 1)}
            />
          </ul>
        )}
        {settings && (
          <>
            <h2 className="ph-h">{t('learn.phone.more')}</h2>
            <ul className="ph-list">
              <GuidanceCard key={settings.guidance ?? ''} settings={settings} saving={saving} onChange={apply} />
              <AutoFixCard settings={settings} saving={saving} onChange={apply} />
              <CuratorCard settings={settings} saving={saving} onChange={apply} />
              <DirectWikiCard settings={settings} saving={saving} onChange={apply} />
              <EveOneCard />
            </ul>
            <h2 className="ph-h">{t('learn.activity.settings')}</h2>
            <ul className="ph-list">
              {(['idle_minutes', 'min_confidence', 'max_per_run'] as Field[]).map((field) => (
                <NumberField key={field} field={field} settings={settings} disabled={saving} onChange={apply} />
              ))}
            </ul>
          </>
        )}
        <h2 className="ph-h">{t('learn.phone.logs')}</h2>
        <ul className="ph-list">
          <PhoneFold title={t('learn.activity.runs')} value={runs?.length || undefined}>
            {runs && runs.length === 0 && <p className="ph-empty">{t('learn.activity.noRuns')}</p>}
            {runs && runs.length > 0 && (
              <ul className="ph-list">
                {runs.map((run) => (
                  <PhoneRun key={run.id} run={run} />
                ))}
              </ul>
            )}
          </PhoneFold>
          <DiaryCards version={version} />
          <PhoneFold title={t('learn.activity.tech')}>
            <PhoneFacts
              facts={[
                [t('learn.activity.vault'), status.vault_is_git ? t('learn.activity.yes') : t('learn.activity.no')],
                [t('learn.activity.provider'), status.provider ?? t('learn.activity.sameProvider')],
                [
                  t('learn.activity.figureTokens'),
                  metrics
                    ? `${new Intl.NumberFormat(i18n.language).format(metrics.tokens)} (${t('learn.activity.figureTokensToday', { count: metrics.tokens_today })})`
                    : '',
                ],
                ['harness2', harness],
              ]}
            />
          </PhoneFold>
        </ul>
      </>
    );
  }

  return (
    <div className="lrn-activity">
      {metrics && <FiguresLine metrics={metrics} />}
      {settings && (
        <LoopCard
          settings={settings}
          running={(status.running ?? []).length > 0}
          saving={saving}
          onChange={(c) => void change(c)}
          onNote={setNote}
          onUndone={() => setVersion((v) => v + 1)}
        />
      )}
      {settings && <GuidanceCard key={settings.guidance ?? ''} settings={settings} saving={saving} onChange={(c) => void change(c)} />}
      {settings && <CuratorCard settings={settings} saving={saving} onChange={(c) => void change(c)} />}
      {settings && <AutoFixCard settings={settings} saving={saving} onChange={(c) => void change(c)} />}
      {settings && <DirectWikiCard settings={settings} saving={saving} onChange={(c) => void change(c)} />}
      <EveOneCard />
      {settings && (
        <section className="lrn-card" aria-labelledby="lrn-set-title">
          <div className="lrn-card-head">
            <h3 id="lrn-set-title">{t('learn.activity.settings')}</h3>
            <p className="lrn-meta">{t('learn.activity.settingsHint')}</p>
          </div>
          <div className="lrn-settings">
            {(['idle_minutes', 'min_confidence', 'max_per_run'] as Field[]).map((field) => (
              <NumberField
                key={field}
                field={field}
                settings={settings}
                disabled={saving}
                onChange={(c) => void change(c)}
              />
            ))}
          </div>
        </section>
      )}
      {note && (
        <p className={note.ok ? 'lrn-note' : 'lrn-note lrn-note-bad'} role="status">
          {note.text}
        </p>
      )}
      <section className="lrn-card" aria-labelledby="lrn-runs-title">
        <div className="lrn-card-head">
          <h3 id="lrn-runs-title">{t('learn.activity.runs')}</h3>
          {runs && runs.length > 0 && <span className="lrn-meta">{t('learn.activity.runsCount', { count: runs.length })}</span>}
        </div>
        {runs && runs.length === 0 && <p className="lrn-empty">{t('learn.activity.noRuns')}</p>}
        {runs && runs.length > 0 && (
          <div className="lrn-log-wrap">
            <table className="lrn-log">
              <thead>
                <tr>
                  <th scope="col">{t('learn.activity.colWhen')}</th>
                  <th scope="col">{t('learn.activity.colChat')}</th>
                  <th scope="col">{t('learn.activity.colResult')}</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((run) => (
                  <RunRow key={run.id} run={run} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <DiaryCards version={version} />
      <details className="lrn-tech">
        <summary>{t('learn.activity.tech')}</summary>
        <dl className="lrn-facts">
          <div>
            <dt>{t('learn.activity.vault')}</dt>
            <dd>{status.vault_is_git ? t('learn.activity.yes') : t('learn.activity.no')}</dd>
          </div>
          <div>
            <dt>{t('learn.activity.provider')}</dt>
            <dd>{status.provider ?? t('learn.activity.sameProvider')}</dd>
          </div>
          <div>
            <dt>harness2</dt>
            <dd>{harness}</dd>
          </div>
        </dl>
      </details>
    </div>
  );
}
