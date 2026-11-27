// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { type FormEvent, useEffect, useReducer, useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  createJob,
  createWebhook,
  deleteJob,
  deleteWebhook,
  type Job,
  type JobInput,
  type JobsMeta,
  jobsMeta,
  listJobs,
  listWebhooks,
  patchJob,
  rotateWebhook,
  runJob,
  type ScheduleKind,
  setWebhookEnabled,
  type Webhook,
  type WebhookSecret,
} from './api';
import { matchesProject, ProjectFilter, ProjectLabel, useProjectNames } from '../projects/labels';
import { jobErrorMessage } from './errors';
import { currentOptions, formatDateTime, usableZone } from '../../ui/datetime';
import { displayState, useDisplay } from '../../ui/display';

function useLocaleTime() {
  useTranslation(); // re-render on a language change
  // A job's times show in the job's own zone, in the date and clock format of Settings.
  return (iso: string, timeZone?: string) => {
    const options = currentOptions();
    return formatDateTime(iso, { ...options, timeZone: usableZone(timeZone) ?? options.timeZone });
  };
}

/** Reminders and scheduled jobs (EVE-037) plus incoming webhook management (EVE-040).
 * With ``projectId`` it shows one project's reminders (a tab of the project page, EVE-096);
 * without it every reminder is shown with its project label and a project filter (Y2). */
export function JobsPage({ projectId, compact = false }: { projectId?: string; compact?: boolean } = {}) {
  const { t } = useTranslation();
  const projects = useProjectNames(!projectId);
  const [filter, setFilter] = useState('');
  const time = useLocaleTime();
  const display = useDisplay();
  const [meta, setMeta] = useState<JobsMeta | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState('');
  const [kind, setKind] = useState<ScheduleKind>('once');
  const [runAt, setRunAt] = useState('');
  const [cron, setCron] = useState('0 8 * * 1-5');
  const [intervalMinutes, setIntervalMinutes] = useState(60);
  const [action, setAction] = useState<JobInput['action']>('remind');
  const [payload, setPayload] = useState('');

  const [version, reload] = useReducer((n: number) => n + 1, 0);

  useEffect(() => {
    let active = true;
    Promise.all([jobsMeta(), listJobs(projectId)])
      .then(([m, list]) => {
        if (!active) return;
        setMeta(m);
        setJobs(list);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [version, projectId]);

  async function run(fn: () => Promise<unknown>) {
    try {
      await fn();
      setError(null);
    } catch (err) {
      setError(jobErrorMessage(err, t));
    }
    reload();
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    // datetime-local has no zone; the server reads it in the job's timezone (Asia/Ho_Chi_Minh).
    const schedule =
      kind === 'once'
        ? { kind, run_at: runAt }
        : kind === 'cron'
          ? { kind, cron }
          : { kind, interval_minutes: intervalMinutes };
    // A new job uses the time zone chosen in Settings › Display (M9.2); without one the
    // server's EVE_TIMEZONE applies. Jobs already made keep their own zone.
    const zone = displayState().prefs.timezone;
    const timed = zone ? { ...schedule, timezone: zone } : schedule;
    await run(async () => {
      await createJob(
        projectId
          ? { name, schedule: timed, action, payload, project_id: projectId }
          : { name, schedule: timed, action, payload },
      );
      setName('');
      setPayload('');
    });
  }

  return (
    <section className={compact ? 'tasks-panel tasks-compact' : 'tasks-panel'}>
      <div className="tasks-toolbar">
        {!compact && <h2>{t('tasks.jobs.title')}</h2>}
        {!projectId && <ProjectFilter projects={projects} value={filter} onChange={setFilter} />}
        {meta && <span className="muted">{t('tasks.jobs.timezone', { tz: display.prefs.timezone ?? meta.timezone })}</span>}
        {meta && !meta.scheduler_running && <span className="error">{t('tasks.jobs.schedulerOff')}</span>}
      </div>
      {error && <p className="error">{t('tasks.error', { message: error })}</p>}

      <form className="job-form" onSubmit={(e) => void submit(e)}>
        <label>
          {t('tasks.jobs.name')}
          <input required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label>
          {t('tasks.jobs.kind')}
          <select value={kind} onChange={(e) => setKind(e.target.value as ScheduleKind)}>
            {(['once', 'cron', 'interval'] as const).map((k) => (
              <option key={k} value={k}>
                {t(`tasks.jobs.kinds.${k}`)}
              </option>
            ))}
          </select>
        </label>
        {kind === 'once' && (
          <label>
            {t('tasks.jobs.runAt')}
            <input type="datetime-local" required value={runAt} onChange={(e) => setRunAt(e.target.value)} />
          </label>
        )}
        {kind === 'cron' && (
          <label>
            {t('tasks.jobs.cron')}
            <input required value={cron} onChange={(e) => setCron(e.target.value)} />
            <span className="muted">{t('tasks.jobs.cronHint')}</span>
          </label>
        )}
        {kind === 'interval' && (
          <label>
            {t('tasks.jobs.interval')}
            <input
              type="number"
              min={5}
              required
              value={intervalMinutes}
              onChange={(e) => setIntervalMinutes(Number(e.target.value))}
            />
          </label>
        )}
        <label>
          {t('tasks.jobs.action')}
          <select value={action} onChange={(e) => setAction(e.target.value as JobInput['action'])}>
            <option value="remind">{t('tasks.jobs.actions.remind')}</option>
            <option value="prompt">{t('tasks.jobs.actions.prompt')}</option>
          </select>
        </label>
        <label className="wide">
          {t('tasks.jobs.payload')}
          <textarea required maxLength={4000} rows={2} value={payload} onChange={(e) => setPayload(e.target.value)} />
        </label>
        <button type="submit">{t('tasks.jobs.create')}</button>
      </form>

      {jobs.length === 0 && <p className="muted">{t('tasks.jobs.empty')}</p>}
      <ul className="job-list">
        {jobs.filter((job) => matchesProject(job.project_id, filter)).map((job) => (
          <li key={job.id} className={job.enabled ? '' : 'disabled'}>
            <div>
              <strong>{job.name}</strong>{' '}
              <span className="tag">
                {job.schedule_kind === 'cron'
                  ? job.cron
                  : job.schedule_kind === 'interval'
                    ? `${job.interval_minutes}′`
                    : t('tasks.jobs.kinds.once')}
              </span>{' '}
              <span className="tag">{t(`tasks.jobs.actions.${job.action}`)}</span>
              {!projectId && job.project_id && <ProjectLabel project={projects.get(job.project_id)} />}
            </div>
            <div className="muted">
              {job.next_run_at
                ? t('tasks.jobs.next', { when: time(job.next_run_at, job.timezone) })
                : t('tasks.jobs.next', { when: t('tasks.jobs.never') })}
              {job.last_run_at &&
                ` · ${t('tasks.jobs.last', { when: time(job.last_run_at, job.timezone), status: job.last_status ?? '' })}`}
            </div>
            <div className="inbox-actions">
              <button type="button" onClick={() => void run(() => patchJob(job.id, { enabled: !job.enabled }))}>
                {job.enabled ? t('tasks.jobs.pause') : t('tasks.jobs.resume')}
              </button>
              <button type="button" onClick={() => void run(() => runJob(job.id))}>
                {t('tasks.jobs.run')}
              </button>
              <button
                type="button"
                className="icon"
                onClick={() => {
                  if (window.confirm(t('tasks.jobs.confirmDelete', { name: job.name }))) void run(() => deleteJob(job.id));
                }}
              >
                {t('tasks.jobs.delete')}
              </button>
            </div>
          </li>
        ))}
      </ul>
      {!projectId && <WebhooksPanel />}
    </section>
  );
}

function WebhooksPanel() {
  const { t } = useTranslation();
  const [hooks, setHooks] = useState<Webhook[]>([]);
  const [name, setName] = useState('');
  const [scheme, setScheme] = useState<Webhook['scheme']>('eve');
  const [action, setAction] = useState<Webhook['action']>('inbox');
  const [secret, setSecret] = useState<WebhookSecret | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [version, reload] = useReducer((n: number) => n + 1, 0);

  useEffect(() => {
    let active = true;
    listWebhooks()
      .then((list) => {
        if (active) setHooks(list);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [version]);

  async function run(fn: () => Promise<unknown>) {
    try {
      await fn();
      setError(null);
    } catch (err) {
      setError((err as Error).message);
    }
    reload();
  }

  return (
    <div className="webhooks">
      <h3>{t('tasks.webhooks.title')}</h3>
      <p className="muted">{t('tasks.webhooks.intro')}</p>
      {error && <p className="error">{t('tasks.error', { message: error })}</p>}
      <form
        className="inline-form"
        onSubmit={(e) => {
          e.preventDefault();
          void run(async () => {
            setSecret(await createWebhook({ name, scheme, action }));
            setName('');
          });
        }}
      >
        <input
          required
          aria-label={t('tasks.webhooks.name')}
          placeholder={t('tasks.webhooks.name')}
          maxLength={100}
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <select
          aria-label={t('tasks.webhooks.scheme')}
          value={scheme}
          onChange={(e) => setScheme(e.target.value as Webhook['scheme'])}
        >
          <option value="eve">Eve One (HMAC + timestamp)</option>
          <option value="github">GitHub</option>
        </select>
        <select
          aria-label={t('tasks.webhooks.action')}
          value={action}
          onChange={(e) => setAction(e.target.value as Webhook['action'])}
        >
          <option value="inbox">{t('tasks.webhooks.actions.inbox')}</option>
          <option value="kanban">{t('tasks.webhooks.actions.kanban')}</option>
        </select>
        <button type="submit">{t('tasks.webhooks.create')}</button>
      </form>
      {secret && (
        <div className="secret-once" role="alert">
          <p>{t('tasks.webhooks.secretOnce')}</p>
          <code>{secret.secret}</code>
          <p className="muted">
            {t('tasks.webhooks.url')}: <code>{secret.endpoint.path}</code>
          </p>
        </div>
      )}
      <ul className="job-list">
        {hooks.map((hook) => (
          <li key={hook.id} className={hook.enabled ? '' : 'disabled'}>
            <div>
              <strong>{hook.name}</strong> <span className="tag">{hook.scheme}</span>{' '}
              <span className="tag">{t(`tasks.webhooks.actions.${hook.action}`)}</span>
            </div>
            <div className="muted">
              <code>{hook.path}</code> · {t('tasks.webhooks.received', { count: hook.received_count })}
            </div>
            <div className="inbox-actions">
              <button type="button" onClick={() => void run(async () => setSecret(await rotateWebhook(hook.id)))}>
                {t('tasks.webhooks.rotate')}
              </button>
              <button type="button" onClick={() => void run(() => setWebhookEnabled(hook.id, !hook.enabled))}>
                {hook.enabled ? t('tasks.webhooks.disable') : t('tasks.webhooks.enable')}
              </button>
              <button
                type="button"
                className="icon"
                onClick={() => {
                  if (window.confirm(t('tasks.webhooks.confirmDelete', { name: hook.name })))
                    void run(() => deleteWebhook(hook.id));
                }}
              >
                {t('tasks.webhooks.delete')}
              </button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
