// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// What the views of one meeting share (v0.1.30): the head with its scrolling part, the facts, the marks
// and what happens to the sound.
import { ArrowLeft, Circle, CircleCheck, LoaderCircle, Play } from 'lucide-react';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router';

import { PhoneHead } from '../../shell/phone/PhoneBar';
import { formatDate, formatDateTime } from '../../ui/datetime';
import type { SheetEntry } from '../../ui/Sheet';
import { usePhone } from '../../ui/usePhone';
import type { Meeting } from './api';
import { clock, MARK_ICONS, type Place, PlaceTag, shortClock } from './common';

/** What stands around every view of one meeting. */
export interface Head {
  title: string;
  place?: ReactNode;
  badge?: ReactNode;
  menu?: readonly SheetEntry[];
  /** The same as ``menu``, as icons at the right of a computer's head. */
  buttons?: ReactNode;
  /** What went wrong, above everything else. */
  note?: ReactNode;
  /** Another way back than the list. */
  back?: { label: string; onClick: () => void };
}

/** The head of the page and its scrolling part. On a phone ``under`` stands between the two (tabs, the
 * player) and ``foot`` below, so neither lies over the text. */
export function Frame({ title, place, badge, menu, buttons, note, back, under, foot, flush, children }: Head & { under?: ReactNode; foot?: ReactNode; flush?: boolean; children: ReactNode }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const navigate = useNavigate();
  const away = back ?? { label: t('meetings.back'), onClick: () => void navigate('/meetings') };
  if (phone)
    return (
      <section className="mt-ph">
        <PhoneHead title={title} sub={place ?? ''} back={away} bell={false} menu={menu} noHelp />
        {under}
        <div className={flush ? 'mt-scroll' : 'mt-scroll mt-pad'}>
          {note}
          {children}
        </div>
        {foot && <footer className="mt-foot">{foot}</footer>}
      </section>
    );
  return (
    <section className="page mt-page">
      <header className="mt-head">
        {back ? (
          <button type="button" className="ibtn" aria-label={back.label} title={back.label} onClick={back.onClick}>
            <ArrowLeft aria-hidden="true" />
          </button>
        ) : (
          <Link to="/meetings" className="ibtn" aria-label={away.label} title={away.label}>
            <ArrowLeft aria-hidden="true" />
          </Link>
        )}
        <h2>{title}</h2>
        {place}
        {badge}
        <span className="spacer" />
        {buttons}
      </header>
      {note}
      {children}
      {foot && <footer className="mt-foot">{foot}</footer>}
    </section>
  );
}

export function Step({ state, text }: { state: 'done' | 'now' | 'next'; text: string }) {
  const Icon = state === 'done' ? CircleCheck : state === 'now' ? LoaderCircle : Circle;
  return (
    <p className={`mt-step ${state}`}>
      <Icon aria-hidden="true" />
      <span>{text}</span>
    </p>
  );
}

/** When the sound is removed, and the way to keep it. */
export function KeepLine({ meeting, onKeep }: { meeting: Meeting; onKeep: () => void }) {
  const { t } = useTranslation();
  if (!meeting.has_audio) return <p className="mt-keep muted">{t('meetings.saved.deleted')}</p>;
  return (
    <p className="mt-keep">
      <span>
        {meeting.keep_audio || meeting.audio_delete_at === null
          ? t('meetings.saved.kept')
          : t('meetings.saved.autoDelete', { when: formatDate(meeting.audio_delete_at) })}
      </span>
      <button type="button" className="btn-link" onClick={onKeep}>
        {t(meeting.keep_audio ? 'meetings.saved.unkeep' : 'meetings.saved.keep')}
      </button>
    </p>
  );
}

/** The moments marked while recording. */
export function Marked({ meeting, onPlay }: { meeting: Meeting; onPlay?: (ms: number) => void }) {
  const { t } = useTranslation();
  return (
    <div className="mt-card">
      <h2>{t('meetings.saved.marks')}</h2>
      {meeting.marks.length === 0 ? (
        <p className="muted small">{t('meetings.saved.noMarks')}</p>
      ) : (
        <ul className="mt-marked">
          {[...meeting.marks]
            .sort((a, b) => a.at_ms - b.at_ms)
            .map((mark) => {
              const Icon = MARK_ICONS[mark.kind];
              const kind = t(`meetings.marks.${mark.kind}`);
              const time = shortClock(mark.at_ms);
              return (
                <li key={`${mark.kind}${mark.at_ms}`}>
                  <Icon aria-hidden="true" />
                  <span>{kind}</span>
                  <time>{time}</time>
                  {onPlay && (
                    <button type="button" className="ibtn" aria-label={t('meetings.saved.jump', { time, kind })} title={t('meetings.saved.jumpWord')} onClick={() => onPlay(mark.at_ms)}>
                      <Play aria-hidden="true" />
                    </button>
                  )}
                </li>
              );
            })}
        </ul>
      )}
    </div>
  );
}

export function Facts({ meeting, projects }: { meeting: Meeting; projects: readonly Place[] }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const people = meeting.attendees.map((a) => (a.role ? `${a.name} (${a.role})` : a.name));
  const facts: (readonly [string, ReactNode])[] = [
    [t('meetings.saved.when'), formatDateTime(meeting.started_at)],
    ...(meeting.duration_ms > 0 ? [[t('meetings.saved.length'), clock(meeting.duration_ms)] as const] : []),
    [t('meetings.saved.kind'), t(`meetings.kinds.${meeting.kind}`)],
    ...(phone ? [] : [[t('meetings.saved.place'), <PlaceTag key="place" projectId={meeting.project_id} projects={projects} />] as const]),
    [t('meetings.saved.people'), people.join(', ') || t('meetings.saved.nobody')],
    [t('meetings.saved.consent'), t('meetings.saved.consentText', { when: formatDateTime(meeting.consent_at) })],
  ];
  return (
    <div className="mt-card">
      <h2>{t('meetings.saved.info')}</h2>
      <dl className="mt-facts">
        {facts.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
