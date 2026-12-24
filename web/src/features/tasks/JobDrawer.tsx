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
import { PhoneHead } from '../../shell/phone/PhoneBar';
import { PhoneFold, PhoneItem, PhoneSeg, PhoneSelect, PhoneSwitch } from '../../ui/phoneKit';
import { useLayer, useLeave } from '../../ui/Sheet';
import { useForget, useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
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
  const kept = `job.${job?.id ?? 'new'}`;
  useForget(`${kept}.run.`);
  const [action, setAction] = useKept<Job['action']>(`${kept}.action`, job?.action ?? 'remind');
  const [name, setName] = useKept(`${kept}.name`, job?.name ?? '');
  const [payload, setPayload] = useKept(`${kept}.payload`, job?.payload ?? '');
  const [draft, setDraft] = useKept<ScheduleDraft>(`${kept}.schedule`, () => draftOf(job));
  const [error, setError] = useKeptNote<string | null>(`${kept}.error`, null);
  const [runs, setRuns] = useState<JobRun[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [level, setLevel] = useKept<ToolMode>(`${kept}.level`, job?.tool_mode ?? 'full');
  const phone = usePhone();
  const [remember, setRemember] = useKept(`${kept}.remember`, job?.remember_last ?? false);
  // On a phone the form is a screen of its own: closing it asks first, and Back closes only the form.
  const filled = JSON.stringify([action, name, payload, draft, level, remember]);
  const [untouched] = useKeptNote(`${kept}.untouched`, filled);
  const leave = useLeave(!busy && filled !== untouched, onClose);
  useLayer(leave);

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
    const extra = action === 'prompt' ? { tool_mode: level, remember_last: remember } : {};
    setBusy(true);
    try {
      const saved = job
        ? await patchJob(job.id, { name, payload, schedule, ...extra })
        : await createJob({
            name,
            payload,
            action: action === 'prompt' ? 'prompt' : 'remind',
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

  if (phone) {
    const title = job ? t('tasks.jobForm.titleEdit') : t('tasks.jobForm.titleNew');
    return (
      <section className="tk-ph-job" aria-label={title}>
        <PhoneHead title={title} back={{ label: t('tasks.drawer.close'), onClick: leave }} bell={false} noHelp />
        <form onSubmit={(e) => void submit(e)}>
          {!job && (
            <PhoneSeg
              label={t('tasks.jobForm.kind')}
              value={action === 'prompt' ? 'prompt' : 'remind'}
              options={(['remind', 'prompt'] as const).map((a) => ({ id: a, label: t(`tasks.phone.kinds.${a}`) }))}
              onChange={setAction}
            />
          )}
          <div className="ph-form">
            <label>
              {t('tasks.jobForm.name')}
              <input required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            {action !== 'site_sync' && (
              <label>
                {action === 'prompt' ? t('tasks.jobForm.payloadPrompt') : t('tasks.jobForm.payloadRemind')}
                <textarea required maxLength={4000} rows={3} value={payload} onChange={(e) => setPayload(e.target.value)} />
              </label>
            )}
          </div>
          <div className="ph-form tk-ph-sched">
            <ScheduleEditor value={draft} onChange={setDraft} />
            {job?.next_runs && job.next_runs.length > 1 && (
              <p className="muted">
                {t('tasks.jobForm.nextRuns')}: {job.next_runs.map((at) => formatDateTime(at)).join(' · ')}
              </p>
            )}
            {zoneShown && <p className="muted">{t('tasks.jobs.timezone', { tz: zoneShown })}</p>}
          </div>
          {action === 'prompt' && !job?.card_id && (
            <ul className="ph-list">
              <PhoneSelect<ToolMode>
                title={t('tasks.jobForm.level')}
                value={level}
                options={(['readonly', 'safe', 'full'] as const).map((m) => ({
                  value: m,
                  label: t(`tasks.jobForm.levels.${m}`),
                  sub: t(`tasks.jobForm.levelHint.${m}`),
                }))}
                onChange={setLevel}
              />
              <PhoneItem
                title={t('tasks.jobForm.rememberLast')}
                right={<PhoneSwitch label={t('tasks.jobForm.rememberLast')} checked={remember} onChange={setRemember} />}
              />
            </ul>
          )}
          <div className="ph-form tk-ph-save">
            {error && (
              <p className="error" role="alert">
                {error}
              </p>
            )}
            <button type="submit" disabled={busy}>
              {job ? t('tasks.jobForm.save') : t('tasks.jobForm.create')}
            </button>
          </div>
        </form>
        {job && (
          <>
            <h2 className="ph-h">{t('tasks.eveTab.run.title')}</h2>
            {!runs || runs.length === 0 ? (
              <p className="ph-empty">{runs === null ? t('common.loading') : t('tasks.eveTab.run.empty')}</p>
            ) : (
              <ul className="ph-list">
                {runs.map((run) => {
                  const took = seconds(run);
                  const line = [
                    t(`tasks.eveTab.run.trigger.${run.trigger}`),
                    t(`tasks.eveTab.run.status.${run.status}`),
                    took !== null ? t('tasks.eveTab.run.took', { seconds: took }) : '',
                  ]
                    .filter(Boolean)
                    .join(' · ');
                  return run.error || run.output ? (
                    <PhoneFold key={run.id} name={`${kept}.run.${run.id}`} title={formatDateTime(run.started_at)} sub={run.error ? <em>{line}</em> : line}>
                      <pre className="tk-ph-out">{run.error || run.output}</pre>
                    </PhoneFold>
                  ) : (
                    <PhoneItem key={run.id} title={formatDateTime(run.started_at)} sub={line} />
                  );
                })}
              </ul>
            )}
          </>
        )}
      </section>
    );
  }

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
        {/* The site copy has a fixed address: only its name and time can change. */}
        {action !== 'site_sync' && (
          <label className="tk-field">
            <span>{action === 'prompt' ? t('tasks.jobForm.payloadPrompt') : t('tasks.jobForm.payloadRemind')}</span>
            <textarea required maxLength={4000} rows={3} value={payload} onChange={(e) => setPayload(e.target.value)} />
          </label>
        )}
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
