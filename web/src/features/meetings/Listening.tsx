// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// From the sound of a meeting to its words (v0.1.30, EVE-170): how far the listening is, and why there
// are no words yet with the way to start.
import { FileText, RotateCcw } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { ApiError } from '../../api';
import { formatDateTime } from '../../ui/datetime';
import { listenMeeting, type Meeting } from './api';
import { meetingError } from './common';
import { Step } from './MeetingParts';

export function Listening({ meeting }: { meeting: Meeting }) {
  const { t } = useTranslation();
  const { done, total, checking } = meeting.progress ?? { done: 0, total: 1, checking: false };
  const all = done >= total;
  return (
    <div className="mt-card">
      <h2>{t('meetings.hear.title')}</h2>
      <div className="mt-seg" role="img" aria-label={t('meetings.hear.parts', { done, total })}>
        {Array.from({ length: total }, (_, k) => (
          <i key={k} className={k < done ? 'done' : k === done && !meeting.wait_until ? 'now' : undefined} />
        ))}
      </div>
      <div role="status">
        <Step state="done" text={t('meetings.proc.sent')} />
        <Step state={all ? 'done' : 'now'} text={all ? t('meetings.hear.wordsDone') : t('meetings.hear.words', { now: done + 1, total })} />
        <Step state={all ? (checking ? 'now' : 'done') : 'next'} text={t('meetings.hear.again')} />
        <Step state={all && !checking ? 'now' : 'next'} text={t('meetings.hear.split')} />
      </div>
      {meeting.wait_until && (
        <p className="note-warn" role="status">
          {t(`meetings.hear.${meeting.wait_reason === 'quota' || meeting.wait_reason === 'busy' ? meeting.wait_reason : 'down'}`, { when: formatDateTime(meeting.wait_until) })}
        </p>
      )}
      <p className="muted small">{t('meetings.hear.close')}</p>
    </div>
  );
}

/** Reasons that are settled on the page Models. */
const AT_MODELS = ['no_key', 'key_refused', 'no_model'];

/** A meeting that has its sound alone. */
export function NoWords({ meeting, onStarted }: { meeting: Meeting; onStarted: (meeting: Meeting) => void }) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /** What the last press found: a key taken away since the page was read. */
  const [noKey, setNoKey] = useState(false);
  const reason = noKey ? 'no_key' : meeting.words_error;
  if (!meeting.has_audio && !reason) return null;

  async function start() {
    setBusy(true);
    setError(null);
    try {
      onStarted(await listenMeeting(meeting.id));
    } catch (err) {
      if (err instanceof ApiError && err.details.reason === 'no_key') setNoKey(true);
      else setError(meetingError(err, t));
    }
    setBusy(false);
  }

  return (
    <div className="mt-card">
      <h2>{t('meetings.hear.card')}</h2>
      <p className={reason ? undefined : 'muted'}>
        {reason ? t([`meetings.hear.reasons.${reason}`, 'meetings.hear.reasons.generic']) : t('meetings.hear.none')}
      </p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {meeting.has_audio && (
        <div className="mt-two">
          {reason && AT_MODELS.includes(reason) && (
            <Link className="secondary" to="/settings/models">
              {t('meetings.hear.models')}
            </Link>
          )}
          <button type="button" disabled={busy} onClick={() => void start()}>
            {reason ? <RotateCcw aria-hidden="true" /> : <FileText aria-hidden="true" />}
            {t(reason ? 'meetings.hear.retry' : 'meetings.hear.start')}
          </button>
        </div>
      )}
    </div>
  );
}
