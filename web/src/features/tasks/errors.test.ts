// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { afterEach, describe, expect, it } from 'vitest';

import { ApiError } from '../../api';
import i18n from '../../i18n';
import './i18n';
import { JOB_ERROR_CODES, jobErrorMessage } from './errors';

const t = i18n.t.bind(i18n);

function apiError(code: string, details: Record<string, unknown> = {}, message = 'english text'): ApiError {
  return new ApiError(400, code, message, null, details);
}

describe('jobErrorMessage', () => {
  afterEach(async () => {
    await i18n.changeLanguage('vi');
  });

  it('shows Vietnamese for a reminder in the past (finding N-2)', async () => {
    await i18n.changeLanguage('vi');
    expect(jobErrorMessage(apiError('run_at_in_past', {}, 'run_at must be in the future'), t)).toBe(
      'Thời điểm nhắc phải ở tương lai.',
    );
  });

  it('shows English when the UI is in English', async () => {
    await i18n.changeLanguage('en');
    expect(jobErrorMessage(apiError('run_at_in_past'), t)).toBe('The reminder time must be in the future.');
  });

  it('fills limits from error.details', async () => {
    await i18n.changeLanguage('vi');
    expect(jobErrorMessage(apiError('interval_out_of_range', { min: 5, max: 44640 }), t)).toBe(
      'Số phút phải từ 5 đến 44640.',
    );
    expect(jobErrorMessage(apiError('job_text_length', { max: 4000 }), t)).toBe(
      'Nội dung phải có từ 1 đến 4000 ký tự.',
    );
  });

  it('maps cron and engine errors', async () => {
    await i18n.changeLanguage('vi');
    expect(jobErrorMessage(apiError('invalid_cron'), t)).toMatch(/^Biểu thức cron không hợp lệ/);
    expect(jobErrorMessage(apiError('unknown_engine'), t)).toBe('Engine AI đã chọn không có sẵn trên máy chủ.');
  });

  it('falls back to the server message for codes it does not know', () => {
    expect(jobErrorMessage(apiError('something_new', {}, 'raw'), t)).toBe('raw');
    expect(jobErrorMessage(new Error('network down'), t)).toBe('network down');
  });

  it('has a translated, non-English-fallback message for every code in every language', () => {
    for (const lng of Object.keys(i18n.store.data)) {
      for (const code of JOB_ERROR_CODES) {
        const key = `tasks.jobs.errors.${code}`;
        expect(i18n.exists(key, { lng, fallbackLng: false }), `${lng}: ${key}`).toBe(true);
      }
    }
  });
});
