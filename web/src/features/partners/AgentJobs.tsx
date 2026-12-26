// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The job list at the top of the "Công việc" tab (v0.1.4): what the assistant is working on or
// waits for, from Team jobs, goals and Quy trình runs, with a filter by source and by state.
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { formatDateTime } from '../../ui/datetime';
import type { AgentJob } from './api';

const BUCKETS = ['needs_you', 'running', 'waiting', 'done'] as const;
const SOURCES = ['team', 'goal', 'workflow'] as const;

export function AgentJobs({ jobs, failed }: { jobs: AgentJob[] | null; failed: boolean }) {
  const { t } = useTranslation();
  const [source, setSource] = useState('');
  const [bucket, setBucket] = useState('');
  const shown = useMemo(
    () => (jobs ?? []).filter((j) => (!source || j.source === source) && (!bucket || j.bucket === bucket)),
    [jobs, source, bucket],
  );
  const total = jobs?.length ?? 0;
  return (
    <section aria-labelledby="pt-jobs" className="pt-jobs">
      <h3 id="pt-jobs">{t('partners.jobs.title')}</h3>
      <div className="pt-jobs-filters">
        <label>
          <span>{t('partners.jobs.source')}</span>
          <select value={source} onChange={(e) => setSource(e.target.value)}>
            <option value="">{t('partners.jobs.allSources', { count: total })}</option>
            {SOURCES.map((s) => (
              <option key={s} value={s}>
                {t(`partners.jobs.sources.${s}`)}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span>{t('partners.jobs.state')}</span>
          <select value={bucket} onChange={(e) => setBucket(e.target.value)}>
            <option value="">{t('partners.jobs.allStates', { count: total })}</option>
            {BUCKETS.map((b) => (
              <option key={b} value={b}>
                {t(`partners.jobs.buckets.${b}`)}
              </option>
            ))}
          </select>
        </label>
      </div>
      {failed && <p className="error">{t('partners.jobs.failed')}</p>}
      {jobs === null && !failed && <p className="muted">{t('common.loading')}</p>}
      {jobs !== null && total === 0 && <p className="muted">{t('partners.jobs.empty')}</p>}
      {jobs !== null && total > 0 && shown.length === 0 && <p className="muted">{t('partners.noMatch')}</p>}
      <ul className="pt-job-list">
        {shown.map((j) => {
          const body = (
            <>
              <span className="pt-job-chips">
                <span className={`pt-chip-state is-${j.bucket}`}>{t(j.outcome ? `partners.jobs.outcomes.${j.outcome}` : `partners.jobs.buckets.${j.bucket}`)}</span>
                <span className="pt-chip-src">{t(`partners.jobs.sources.${j.source}`)}</span>
              </span>
              <b>{j.title}</b>
              <small className="muted">
                {[j.detail, j.updated_at ? formatDateTime(j.updated_at) : ''].filter(Boolean).join(' · ')}
              </small>
            </>
          );
          return (
            <li key={j.id}>
              {j.href ? (
                <Link className="pt-job" to={j.href}>
                  {body}
                </Link>
              ) : (
                <div className="pt-job">{body}</div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
