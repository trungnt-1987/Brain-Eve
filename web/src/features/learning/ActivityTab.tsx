// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Hoạt động" (round 11, H6): the "Tạm dừng tự học" switch and three numbers for this Brain
// (each can go back to the server default), the recent runs, and the technical details.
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
import { formatDateTime } from '../../ui/datetime';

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
  const label = useLabel();
  const names: Record<Field, string> = { idle_minutes: 'idle', min_confidence: 'confidence', max_per_run: 'perRun' };
  const name = names[field];
  const chosen = settings.chosen.includes(field);
  const choices = CHOICES[field].includes(settings[field]) ? CHOICES[field] : [...CHOICES[field], settings[field]];
  const id = `lrn-set-${field}`;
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

function RunRow({ run }: { run: Run }) {
  const { t } = useTranslation();
  const title =
    run.conversation_title === null
      ? t('learn.activity.runGone')
      : run.conversation_title || t('learn.activity.runUntitled');
  return (
    <li className="lrn-run">
      <span className={`lrn-badge lrn-run-${run.status}`}>
        {t(`learn.activity.runStatus.${run.status}`, { defaultValue: run.status })}
      </span>
      {run.conversation_title === null ? (
        <span>{title}</span>
      ) : (
        <Link to={`/chat?c=${encodeURIComponent(run.conversation_id)}`} title={t('learn.activity.runOpen')}>
          {title}
        </Link>
      )}
      <span className="lrn-meta">
        {formatDateTime(run.started_at)}
        {run.written > 0 && ` · ${t('learn.activity.runWritten', { count: run.written })}`}
        {run.error && ` · ${run.error}`}
      </span>
    </li>
  );
}

interface Props {
  status: LearningStatus;
  onSettings: (settings: LearningSettings) => void;
}

export function ActivityTab({ status, onSettings }: Props) {
  const { t } = useTranslation();
  const [settings, setSettings] = useState<LearningSettings | null>(null);
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [saving, setSaving] = useState(false);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);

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
  }, [t]);

  async function change(next: SettingsChange) {
    const before = settings;
    setSaving(true);
    setNote(null);
    // The switch moves at once; a refused change puts it back.
    if (before && next.paused !== undefined) setSettings({ ...before, paused: next.paused });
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

  return (
    <div className="lrn-activity">
      {settings && (
        <section className="lrn-part" aria-labelledby="lrn-set-title">
          <label className="lrn-switch">
            <input
              type="checkbox"
              role="switch"
              checked={settings.paused}
              disabled={saving}
              aria-describedby="lrn-pause-hint"
              onChange={(e) => void change({ paused: e.target.checked })}
            />
            <span>{t('learn.activity.pause')}</span>
          </label>
          <p id="lrn-pause-hint" className="lrn-meta">
            {t('learn.activity.pauseHint')}
          </p>
          {!status.enabled && <p className="lrn-warn">{t('learn.activity.offHint')}</p>}
          <h3 id="lrn-set-title">{t('learn.activity.settings')}</h3>
          <p className="lrn-meta">{t('learn.activity.settingsHint')}</p>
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
      <section className="lrn-part" aria-labelledby="lrn-runs-title">
        <h3 id="lrn-runs-title">{t('learn.activity.runs')}</h3>
        {runs && runs.length === 0 && <p className="lrn-empty">{t('learn.activity.noRuns')}</p>}
        {runs && runs.length > 0 && (
          <ul className="lrn-runs">
            {runs.map((run) => (
              <RunRow key={run.id} run={run} />
            ))}
          </ul>
        )}
      </section>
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
            <dd>{status.harness2.note}</dd>
          </div>
        </dl>
      </details>
    </div>
  );
}
