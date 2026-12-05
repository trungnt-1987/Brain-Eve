// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Make or change one of Eve's jobs (a reminder, or a prompt Eve runs and reports on), with the
// friendly schedule (round 10, E4) and the job's run history (E2).
import { X } from 'lucide-react';
import { type FormEvent, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { currentOptions, formatDateTime } from '../../ui/datetime';
import { displayState } from '../../ui/display';
import { createJob, type Job, type JobRun, jobRuns, patchJob, type ToolMode } from './api';
import { clockOf, dayKey, zoneOrDevice } from './dates';
import { jobErrorMessage } from './errors';
import { draftToSchedule, type ScheduleDraft, ScheduleEditor } from './ScheduleEditor';
import { DEFAULT_FRIENDLY, toFriendly } from './schedule';

interface Props {
  /** The job to change; none makes a new one. */
  job: Job | null;
  projectId?: string;
  onSaved: (job: Job) => void;
  onClose: () => void;
}

function draftOf(job: Job | null): ScheduleDraft {
  const zone = zoneOrDevice(job?.timezone ?? currentOptions().timeZone);
  if (!job) return { mode: 'repeat', runAt: '', friendly: { ...DEFAULT_FRIENDLY }, advanced: false, cron: '' };
  if (job.schedule_kind === 'once') {
    const runAt = job.run_at ? `${dayKey(job.run_at, zone)}T${clockOf(job.run_at, zone)}` : '';
    return { mode: 'once', runAt, friendly: { ...DEFAULT_FRIENDLY }, advanced: false, cron: '' };
  }
  const friendly = toFriendly(job);
  return {
    mode: 'repeat',
    runAt: '',
    friendly: friendly ?? { ...DEFAULT_FRIENDLY },
    advanced: friendly === null,
    cron: job.cron ?? '',
  };
}

export function JobDrawer({ job, projectId, onSaved, onClose }: Props) {
  const { t } = useTranslation();
  const [action, setAction] = useState<Job['action']>(job?.action ?? 'remind');
  const [name, setName] = useState(job?.name ?? '');
  const [payload, setPayload] = useState(job?.payload ?? '');
  const [draft, setDraft] = useState<ScheduleDraft>(() => draftOf(job));
  const [error, setError] = useState<string | null>(null);
  const [runs, setRuns] = useState<JobRun[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [level, setLevel] = useState<ToolMode>(job?.tool_mode ?? 'readonly');
  const [remember, setRemember] = useState(job?.remember_last ?? false);

  useEffect(() => {
    if (!job) return undefined;
    let active = true;
    jobRuns(job.id)
      .then((r) => {
        if (active) setRuns(r);
      })
      .catch(() => {
        if (active) setRuns([]);
      });
    return () => {
      active = false;
    };
  }, [job]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const result = draftToSchedule(draft);
    if ('problem' in result) {
      setError(t(`tasks.schedule.invalid.${result.problem}`));
      return;
    }
    // A new job uses the zone of Settings > Hiển thị; a job keeps its own when changed.
    const zone = job?.timezone ?? displayState().prefs.timezone ?? undefined;
    const schedule = zone ? { ...result.schedule, timezone: zone } : result.schedule;
    const changedToFull = level === 'full' && (job?.tool_mode ?? 'readonly') !== 'full';
    if (action === 'prompt' && changedToFull && !window.confirm(t('tasks.jobForm.fullConfirm'))) return;
    const extra =
      action === 'prompt' ? { tool_mode: level, remember_last: remember, confirm_full: changedToFull } : {};
    setBusy(true);
    try {
      const saved = job
        ? await patchJob(job.id, { name, payload, schedule, ...extra })
        : await createJob({
            name,
            payload,
            action,
            schedule,
            ...extra,
            ...(projectId ? { project_id: projectId } : {}),
          });
      onSaved(saved);
    } catch (err) {
      setError(jobErrorMessage(err, t));
    } finally {
      setBusy(false);
    }
  }

  // A new job uses the zone of Settings > Hiển thị; a job keeps its own when changed.
  const zoneShown = job?.timezone ?? displayState().prefs.timezone ?? currentOptions().timeZone;

  const seconds = (run: JobRun) =>
    run.finished_at ? Math.max(0, Math.round((Date.parse(run.finished_at) - Date.parse(run.started_at)) / 1000)) : null;

  return (
    <aside className="tk-drawer" aria-label={job ? t('tasks.jobForm.titleEdit') : t('tasks.jobForm.titleNew')}>
      <div className="tk-drawer-bar">
        <h2>{job ? t('tasks.jobForm.titleEdit') : t('tasks.jobForm.titleNew')}</h2>
        <span className="spacer" />
        <button type="button" className="tk-icon" aria-label={t('tasks.drawer.close')} onClick={onClose}>
          <X aria-hidden="true" />
        </button>
      </div>
      <form className="tk-job-form" onSubmit={(e) => void submit(e)}>
        {!job && (
          <div className="tk-seg" role="radiogroup" aria-label={t('tasks.jobForm.kind')}>
            {(['remind', 'prompt'] as const).map((a) => (
              <button key={a} type="button" role="radio" aria-checked={action === a} onClick={() => setAction(a)}>
                {t(`tasks.jobForm.kinds.${a}`)}
              </button>
            ))}
          </div>
        )}
        <label className="tk-field">
          <span>{t('tasks.jobForm.name')}</span>
          <input required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="tk-field">
          <span>{action === 'prompt' ? t('tasks.jobForm.payloadPrompt') : t('tasks.jobForm.payloadRemind')}</span>
          <textarea required maxLength={4000} rows={3} value={payload} onChange={(e) => setPayload(e.target.value)} />
        </label>
        {action === 'prompt' && !job?.card_id && (
          <>
            <div className="tk-field">
              <span>{t('tasks.jobForm.level')}</span>
              <div className="tk-seg" role="radiogroup" aria-label={t('tasks.jobForm.level')}>
                {(['readonly', 'safe', 'full'] as const).map((m) => (
                  <button key={m} type="button" role="radio" aria-checked={level === m} onClick={() => setLevel(m)}>
                    {t(`tasks.jobForm.levels.${m}`)}
                  </button>
                ))}
              </div>
              <p className="tk-hint">{t(`tasks.jobForm.levelHint.${level}`)}</p>
            </div>
            <label className="tk-check">
              <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
              <span>{t('tasks.jobForm.rememberLast')}</span>
            </label>
          </>
        )}
        <ScheduleEditor value={draft} onChange={setDraft} />
        {job?.next_runs && job.next_runs.length > 1 && (
          <p className="tk-hint">
            {t('tasks.jobForm.nextRuns')}: {job.next_runs.map((at) => formatDateTime(at)).join(' · ')}
          </p>
        )}
        {zoneShown && <p className="tk-hint">{t('tasks.jobs.timezone', { tz: zoneShown })}</p>}
        {error && <p className="error">{error}</p>}
        <div className="tk-actions">
          <button type="submit" className="tk-btn" disabled={busy}>
            {job ? t('tasks.jobForm.save') : t('tasks.jobForm.create')}
          </button>
          <button type="button" className="tk-chip" onClick={onClose}>
            {t('tasks.jobForm.cancel')}
          </button>
        </div>
      </form>

      {job && (
        <section className="tk-section">
          <h3>{t('tasks.eveTab.run.title')}</h3>
          <p className="tk-hint">{t('tasks.eveTab.run.keep')}</p>
          {runs === null ? (
            <p className="tk-hint">{t('common.loading')}</p>
          ) : runs.length === 0 ? (
            <p className="tk-hint">{t('tasks.eveTab.run.empty')}</p>
          ) : (
            <table className="tk-run-table">
              <tbody>
                {runs.map((run) => {
                  const took = seconds(run);
                  return (
                    <tr key={run.id} className={`run-${run.status}`}>
                      <td>{formatDateTime(run.started_at)}</td>
                      <td>{t(`tasks.eveTab.run.trigger.${run.trigger}`)}</td>
                      <td>
                        <span className={`tk-status tk-status-${run.status}`}>{t(`tasks.eveTab.run.status.${run.status}`)}</span>
                        {took !== null && <span className="muted"> · {t('tasks.eveTab.run.took', { seconds: took })}</span>}
                        {(run.error || run.output) && (
                          <details>
                            <summary>{run.error ? t('tasks.eveTab.run.showError') : t('tasks.eveTab.run.showOutput')}</summary>
                            <pre className="tk-run-output">{run.error || run.output}</pre>
                          </details>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </section>
      )}
    </aside>
  );
}
