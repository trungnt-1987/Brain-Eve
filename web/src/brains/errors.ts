// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Messages for what the Brains API refuses.
import type { TFunction } from 'i18next';

import { ApiError } from '../api';

/** Longest Brain name the server keeps (registry.LABEL_MAX). */
export const LABEL_MAX = 60;

/** Shortest password of a "Toàn bộ" file (server brains/sealed.py PASSWORD_MIN). */
export const PASSWORD_MIN = 12;

const KNOWN = [
  'conflict',
  'brain_limit',
  'disk_full',
  'invalid_brain',
  'brain_not_found',
  'validation_error',
  // 2b-2
  'brain_is_default',
  'totp_required',
  'wrong_code',
  'rate_limited',
  'weak_password',
  'wrong_password',
  'password_required',
  'bad_file',
  'newer_eve',
  'file_too_large',
  'upload_offset',
  'transfer_busy',
  // EVE-106: purge waits while a backup reads the Brain's files
  'backup_busy',
  'transfer_not_found',
  'open_folder_off',
  'folder_refused',
  'folder_taken',
  'not_found',
];

function codeOf(err: unknown): string {
  if (!(err instanceof ApiError)) return 'generic';
  // A proxy refusing a large body answers 413 without Eve's error envelope.
  if (err.status === 413) return 'file_too_large';
  return KNOWN.includes(err.code) ? err.code : 'generic';
}

export function brainError(t: TFunction, err: unknown, max: number): string {
  // Two-factor off (5B): the password or PIN confirmed in place of the code.
  if (err instanceof ApiError && err.code === 'wrong_secret') return t('totp.wrongSecret');
  return t(`brains.error.${codeOf(err)}`, { max, chars: LABEL_MAX, min: PASSWORD_MIN });
}

/** The message for a failed background job, from the error code the server kept. */
export function jobError(t: TFunction, code: string | null): string {
  const known = code !== null && KNOWN.includes(code) ? code : 'generic';
  return t(`brains.error.${known}`, { max: 0, chars: LABEL_MAX, min: PASSWORD_MIN });
}
