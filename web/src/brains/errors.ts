// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Messages for what the Brains API refuses.
import type { TFunction } from 'i18next';

import { ApiError } from '../api';

/** Longest Brain name the server keeps (registry.LABEL_MAX). */
export const LABEL_MAX = 60;

const KNOWN = ['conflict', 'brain_limit', 'disk_full', 'invalid_brain', 'brain_not_found', 'validation_error'];

export function brainError(t: TFunction, err: unknown, max: number): string {
  const code = err instanceof ApiError && KNOWN.includes(err.code) ? err.code : 'generic';
  return t(`brains.error.${code}`, { max, chars: LABEL_MAX });
}
