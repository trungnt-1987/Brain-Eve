// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// What the server says about a Meta connection, in the owner's words.
import type { TFunction } from 'i18next';

import { ApiError } from '../../api';

export function message(err: unknown, t: TFunction): string {
  if (!(err instanceof ApiError)) return t('meta.failed');
  if (err.code === 'wrong_secret') return t('totp.wrongSecret');
  if (err.code === 'account_locked') return t('totp.locked');
  if (/public HTTPS/.test(err.message)) return t('meta.needPublic');
  if (/App ID must be/.test(err.message)) return t('meta.badAppId');
  if (/App ID or the App secret is wrong/.test(err.message)) return t('meta.wrongApp');
  if (/App secret does not look right/.test(err.message)) return t('meta.badSecret');
  if (/in use; take it off/.test(err.message)) return t('meta.inUse');
  if (/customer Chatbot answers/.test(err.message)) return t('meta.usedByBot');
  if (/owner's Eve Page/.test(err.message)) return t('meta.usedByOwner');
  if (/sign in with Facebook again/.test(err.message)) return t('meta.signInAgain');
  if (/another Brain answers/.test(err.message)) return t('meta.otherBrain');
  if (err.message.startsWith('Meta')) return t('meta.refused', { reason: err.message });
  return t('meta.failed');
}
