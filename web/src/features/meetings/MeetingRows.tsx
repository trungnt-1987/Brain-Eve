// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The rows of meetings, for the page "Cuộc họp" and the tab of a project (v0.1.30).
import { ArchiveRestore, AudioLines, ChevronRight, Mic, Trash2 } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { EmptyState } from '../../ui/EmptyState';
import { formatDateTime, formatDate } from '../../ui/datetime';
import { usePart } from '../../ui/phoneKit';
import { usePhone } from '../../ui/usePhone';
import { type Limits, listMeetings, type Meeting } from './api';
import { isMoving, meetingError, type Place, PlaceTag, shortClock, StatusBadge } from './common';

const REFRESH_MS = 6000;

/** The meetings (or the trash), read again while one of them is still on its way. */
export function useMeetings(deleted = false) {
  const { t } = useTranslation();
  const [loaded, setLoaded] = useState<{ deleted: boolean; rows: readonly Meeting[]; limits: Limits } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const reload = useCallback(() => setVersion((n) => n + 1), []);
  const now = loaded?.deleted === deleted ? loaded : null;
  const moving = !deleted && (now?.rows.some(isMoving) ?? false);

  useEffect(() => {
    let active = true;
    listMeetings(deleted)
      .then((list) => {
        if (!active) return;
        setLoaded({ deleted, rows: list.meetings, limits: list.limits });
        setError(null);
      })
      .catch((err: unknown) => {
        if (active) setError(meetingError(err, t));
      });
    return () => {
      active = false;
    };
  }, [deleted, version, t]);

  useEffect(() => {
    if (!moving) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') reload();
    }, REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [moving, reload]);

  return { rows: now?.rows ?? null, limits: now?.limits ?? loaded?.limits ?? null, error, setError, reload };
}

export function MeetingRows({
  rows,
  projects,
  empty,
  onRecord,
  onRestore,
  onPurge,
}: {
  rows: readonly Meeting[];
  projects: readonly Place[];
  empty: string;
  /** The button of the empty box on a computer. */
  onRecord?: () => void;
  /** Set in the trash. */
  onRestore?: (meeting: Meeting) => void;
  onPurge?: (meeting: Meeting) => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const { part, more } = usePart(rows);
  if (rows.length === 0) {
    if (phone) return <p className="ph-empty mt-none">{empty}</p>;
    return (
      <EmptyState
        icon={AudioLines}
        title={empty}
        action={
          onRecord && (
            <button type="button" onClick={onRecord}>
              <Mic aria-hidden="true" />
              {t('meetings.record')}
            </button>
          )
        }
      />
    );
  }
  const body = (m: Meeting) => (
    <>
      <span className="mt-row-name">
        <b>{m.title}</b>
        <small>
          {[formatDateTime(m.started_at), m.duration_ms > 0 ? shortClock(m.duration_ms) : '', m.given > 0 ? t('meetings.review.given', { count: m.given }) : ''].filter(Boolean).join(' · ')}
        </small>
      </span>
      <PlaceTag projectId={m.project_id} projects={projects} />
      {onRestore ? (
        <small className="mt-row-purge">{m.purge_at && t('meetings.purgeOn', { when: formatDate(m.purge_at) })}</small>
      ) : (
        <StatusBadge meeting={m} />
      )}
    </>
  );
  return (
    <>
      <ul className="mt-list">
        {part.map((m) => (
          <li key={m.id}>
            {onRestore ? (
              <div className="mt-row trash">
                {body(m)}
                <span className="mt-row-do">
                  <button type="button" className="secondary" aria-label={`${t('meetings.restore')}: ${m.title}`} onClick={() => onRestore(m)}>
                    <ArchiveRestore aria-hidden="true" />
                    {t('meetings.restore')}
                  </button>
                  {onPurge && (
                    <button type="button" className="secondary" aria-label={`${t('meetings.purge.now')}: ${m.title}`} onClick={() => onPurge(m)}>
                      <Trash2 aria-hidden="true" />
                      {t('meetings.purge.now')}
                    </button>
                  )}
                </span>
              </div>
            ) : (
              <Link className="mt-row" to={`/meetings/${m.id}`}>
                {body(m)}
                <ChevronRight className="mt-go" aria-hidden="true" />
              </Link>
            )}
          </li>
        ))}
      </ul>
      {more}
    </>
  );
}
