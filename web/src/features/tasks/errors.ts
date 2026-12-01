// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Turn job API errors into translated text. The server sends a stable `error.code` per
// validation reason (and limits in `error.details`); the English `message` is only a fallback
// for codes this client does not know yet (finding N-2 of the v0.0.0 acceptance test).
import type { TFunction } from 'i18next';

import { ApiError } from '../../api';

/** Codes from server/eve/jobs (schedule.py, service.py, kanban.py, tasks.py, routes.py) that
 * have a message in every language. */
export const JOB_ERROR_CODES = [
  'run_at_in_past',
  'run_at_required',
  'invalid_cron',
  'interval_out_of_range',
  'unknown_timezone',
  'unknown_schedule_kind',
  'unknown_provider',
  'job_name_required',
  'job_text_length',
  'too_many_jobs',
  'invalid_schedule',
  'invalid_job',
  'validation_error',
  // Nhiệm vụ page (M9 PR6): card jobs, job actions, Eve on a card, card links.
  'card_job',
  'job_running',
  'job_not_running',
  'cannot_skip',
  'no_provider',
  'no_due_date',
  'bad_link',
  'too_many_links',
  'invalid_card',
  'conflict',
] as const;

export type JobErrorCode = (typeof JOB_ERROR_CODES)[number];

function isJobErrorCode(code: string): code is JobErrorCode {
  return (JOB_ERROR_CODES as readonly string[]).includes(code);
}

/** The text to show for an error from the jobs API, in the current UI language. */
export function jobErrorMessage(error: unknown, t: TFunction): string {
  if (error instanceof ApiError && isJobErrorCode(error.code)) {
    return t(`tasks.jobs.errors.${error.code}`, { ...error.details });
  }
  return error instanceof Error ? error.message : String(error);
}
