// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Small pieces shared by the meeting screens (v0.1.30): times, badges, the place of a meeting and the
// words for what went wrong.
import type { TFunction } from 'i18next';
import { CircleCheck, FolderLock, Gavel, Globe, type LucideIcon, Star } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { listProjects } from '../projects/api';
import { type Limits, listMeetings, listMembers, type MarkKind, type Meeting, type MeetingStatus, type Member } from './api';
import { MicError } from './live';
import './i18n';
import './meetings.css';

export const MARK_ICONS: Record<MarkKind, LucideIcon> = { important: Star, decision: Gavel, task: CircleCheck };

/** What a phone's file picker offers; the server reads the file itself to be sure. */
export const SOUND_FILES = 'audio/*,video/mp4,video/webm,.m4a,.mp3,.wav,.ogg,.oga,.opus,.flac,.aac,.amr,.3gp,.webm,.mp4';

/** "00:42:08". */
export function clock(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  const two = (n: number) => String(n).padStart(2, '0');
  return `${two(Math.floor(total / 3600))}:${two(Math.floor(total / 60) % 60)}:${two(total % 60)}`;
}

/** "42:08", with hours only when there are any. */
export const shortClock = (ms: number): string => clock(ms).replace(/^00:/, '');

/** "17,8 MB". */
export function megabytes(bytes: number, locale: string): string {
  const mb = bytes / (1024 * 1024);
  return `${mb.toLocaleString(locale, { maximumFractionDigits: mb < 10 ? 1 : 0 })} MB`;
}

const TONES: Record<MeetingStatus, string> = {
  recording: 'danger',
  uploading: 'info',
  processing: 'info',
  listening: 'info',
  voices: 'warn',
  text: 'ok',
  reading: 'info',
  draft: 'warn',
  approved: 'ok',
  saved: 'ok',
  failed: 'warn',
};

export function StatusBadge({ meeting }: { meeting: Pick<Meeting, 'status' | 'wait_until'> }) {
  const { t } = useTranslation();
  const word = meeting.wait_until ? 'waiting' : meeting.status;
  return <span className={`sbadge ${TONES[meeting.status]}`}>{t(`meetings.status.${word}`)}</span>;
}

export interface Place {
  id: string;
  name: string;
}

/** Where a meeting is kept: "Họp chung" or a project. */
export function PlaceTag({ projectId, projects }: { projectId: string | null; projects: readonly Place[] }) {
  const { t } = useTranslation();
  const Icon = projectId ? FolderLock : Globe;
  return (
    <span className={`mt-place${projectId ? ' own' : ''}`}>
      <Icon aria-hidden="true" />
      <span>{placeName(projectId, projects, t)}</span>
    </span>
  );
}

export const placeName = (projectId: string | null, projects: readonly Place[], t: TFunction): string =>
  projectId === null ? t('meetings.common') : (projects.find((p) => p.id === projectId)?.name ?? t('meetings.gone'));

/** The projects in use, by name. */
/** The list until the server has answered. */
export const NO_PLACES: readonly Place[] = [];

export function useProjects(): readonly Place[] {
  const [projects, setProjects] = useState<readonly Place[]>(NO_PLACES);
  useEffect(() => {
    let active = true;
    listProjects()
      .then((rows) => {
        if (active) setProjects(rows.map(({ id, name }) => ({ id, name })));
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);
  return projects;
}

/** What an installation of Eve takes; the server's own defaults until it answers. */
export function useLimits(): Limits {
  const [limits, setLimits] = useState<Limits>({
    max_minutes: 180,
    max_upload_bytes: 600 * 1024 * 1024,
    max_part_bytes: 32 * 1024 * 1024,
    audio_days: 30,
    trash_days: 30,
  });
  useEffect(() => {
    let active = true;
    listMeetings()
      .then((list) => {
        if (active) setLimits(list.limits);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);
  return limits;
}

const MOVING: readonly MeetingStatus[] = ['recording', 'uploading', 'processing', 'listening', 'reading'];
/** Every voice has its name: there is a draft, or one can be written. */
export const isNamed = ({ status }: Pick<Meeting, 'status'>): boolean => status === 'text' || status === 'reading' || status === 'draft' || status === 'approved';

/** The directory: those who took part first, then the people of the project, then everybody else. */
export function usePeople({ attendees, project_id }: Pick<Meeting, 'attendees' | 'project_id'>): [readonly Member[], (member: Member) => void] {
  const [members, setMembers] = useState<readonly Member[]>([]);
  useEffect(() => {
    let active = true;
    listMembers()
      .then((rows) => {
        if (active) setMembers(rows);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);
  const people = useMemo(() => {
    const there = new Set(attendees.map((a) => a.member_id));
    const rank = (m: Member) => (there.has(m.id) ? 0 : project_id !== null && m.project_ids.includes(project_id) ? 1 : 2);
    return [...members].sort((a, b) => rank(a) - rank(b));
  }, [members, attendees, project_id]);
  return [people, (member) => setMembers((all) => [...all, member])];
}

/** Something still happens to it without the person: the page reads it again. */
export const isMoving = (meeting: Pick<Meeting, 'status'>): boolean => MOVING.includes(meeting.status);

/** The name, with what the person does when somebody else in the list has the same one. */
export function nameAmong(who: { name: string; role: string }, all: readonly { name: string }[]): string {
  return who.role && all.filter((one) => one.name === who.name).length > 1 ? `${who.name} (${who.role})` : who.name;
}

export function meetingError(error: unknown, t: TFunction): string {
  if (error instanceof MicError) return t(`meetings.mic.${error.reason}`);
  if (error instanceof ApiError) {
    if (error.status === 507) return t('meetings.errors.disk_full');
    if (error.code === 'not_found') return t('meetings.errors.not_found');
    const { field, reason, status } = error.details;
    // It went a step further on another page or device.
    if (typeof status === 'string') return t('meetings.errors.moved_on');
    if (reason === 'no_key' || reason === 'same_term' || reason === 'voices_open' || reason === 'no_person' || reason === 'no_model' || reason === 'no_brain' || reason === 'mail_off' || reason === 'sent_meanwhile' || reason === 'changed_meanwhile') return t(`meetings.errors.${reason}`);
    if (field === 'format' || field === 'email' || field === 'heard' || field === 'started_at' || field === 'subject') return t(`meetings.errors.${field}`);
  }
  // What the browser throws when nothing answered.
  if (error instanceof TypeError) return t('meetings.errors.offline');
  return t('meetings.errors.generic', { message: error instanceof Error ? error.message : String(error) });
}
