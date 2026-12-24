// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Cuộc họp mới" (v0.1.30): what the meeting is, the words to say before recording, then record here or
// send a recorded file. Nothing starts before everyone agreed.
import { ArrowLeft, Mic, Upload } from 'lucide-react';
import { type ChangeEvent, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useSearchParams } from 'react-router';

import { PhoneHead } from '../../shell/phone/PhoneBar';
import { formatDateTime } from '../../ui/datetime';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import i18n from '../../i18n';
import { createMeeting, fileHead, type MeetingKind, trashMeeting } from './api';
import { meetingError, megabytes, SOUND_FILES, useLimits, useProjects } from './common';
import { KindField, PeopleField, PlaceField } from './fields';
import { openMic, startLive, useLive } from './live';
import { sendFile } from './upload';

export function NewMeeting() {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const phone = usePhone();
  const projects = useProjects();
  const limits = useLimits();
  const live = useLive();
  const file = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useKept('meetings.new.title', () => t('meetings.new.start_name', { when: formatDateTime(new Date()) }));
  const [place, setPlace] = useKept<string | null>('meetings.new.place', params.get('project'));
  const [kind, setKind] = useKept<MeetingKind>('meetings.new.kind', 'project');
  const [people, setPeople] = useKept<readonly string[]>('meetings.new.people', []);
  const [agreed, setAgreed] = useKept('meetings.new.agreed', false);
  const [error, setError] = useKeptNote<string | null>('meetings.new.error', null);
  const [busy, setBusy] = useState(false);

  const about = () => ({ title: title.trim(), kind, project_id: place, member_ids: [...people], consent: agreed });
  const ready = agreed && title.trim() !== '' && !busy;

  async function work(run: () => Promise<string>) {
    setBusy(true);
    setError(null);
    try {
      const id = await run();
      void navigate(`/meetings/${id}`, { replace: true });
    } catch (err) {
      setError(meetingError(err, t));
      setBusy(false);
    }
  }

  const record = () =>
    work(async () => {
      const stream = await openMic();
      let id: string | null = null;
      try {
        const meeting = await createMeeting(about());
        id = meeting.id;
        await startLive(meeting, stream, limits.max_minutes);
        return id;
      } catch (err) {
        stream.getTracks().forEach((track) => track.stop());
        // Nothing was recorded: no empty meeting stays in the list.
        if (id) await trashMeeting(id).catch(() => undefined);
        throw err;
      }
    });

  function choose(event: ChangeEvent<HTMLInputElement>) {
    const chosen = event.target.files?.[0];
    event.target.value = '';
    if (!chosen) return;
    if (chosen.size > limits.max_upload_bytes) {
      setError(t('meetings.errors.too_large_file', { size: megabytes(limits.max_upload_bytes, i18n.language) }));
      return;
    }
    if (chosen.size === 0) {
      setError(t('meetings.failed.reasons.unreadable'));
      return;
    }
    void work(async () => {
      const head = await fileHead(chosen);
      const meeting = await createMeeting({ ...about(), upload: { name: chosen.name.slice(-400), size: chosen.size, head } });
      void sendFile(meeting, chosen);
      return meeting.id;
    });
  }

  const tick = (
    <label className="mt-tick">
      <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
      <span>{t(phone ? 'meetings.new.agreeShort' : 'meetings.new.agree')}</span>
    </label>
  );
  const start = (
    <button type="button" className="mt-big" disabled={!ready || live !== null} onClick={() => void record()}>
      <Mic aria-hidden="true" />
      {t('meetings.new.start')}
    </button>
  );
  const upload = (
    <button type="button" className="secondary mt-big" disabled={!ready} onClick={() => file.current?.click()}>
      <Upload aria-hidden="true" />
      {t(phone ? 'meetings.new.uploadShort' : 'meetings.new.upload')}
    </button>
  );
  const messages = (
    <>
      {live && (
        <p className="note-warn">
          {t('meetings.new.busy')} <Link to={`/meetings/${live.meeting}`}>{t('meetings.new.openBusy')}</Link>
        </p>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </>
  );
  const form = (
    <div className="mt-card">
      <label className="mt-field">
        <span>{t('meetings.new.name')}</span>
        <input maxLength={200} autoComplete="off" value={title} onChange={(e) => setTitle(e.target.value)} />
      </label>
      <PlaceField value={place} projects={projects} onChange={setPlace} />
      <KindField value={kind} onChange={setKind} />
      <PeopleField value={people} projectId={place} projects={projects} onChange={setPeople} />
    </div>
  );
  const notice = (
    <div className="mt-card">
      <h2>{t('meetings.new.notice')}</h2>
      <p>{t('meetings.new.noticeText', { days: limits.audio_days })}</p>
      {!phone && (
        <>
          {tick}
          {start}
          {upload}
          {!agreed && <p className="muted small">{t('meetings.new.hint')}</p>}
          {messages}
        </>
      )}
    </div>
  );
  const picker = <input ref={file} type="file" hidden accept={SOUND_FILES} aria-label={t('meetings.new.upload')} onChange={choose} />;

  if (phone)
    return (
      <section className="mt-ph">
        <PhoneHead
          title={t('meetings.new.title')}
          sub=""
          back={{ label: t('meetings.back'), onClick: () => void navigate('/meetings') }}
          bell={false}
          full
          noHelp
        />
        <div className="mt-scroll mt-pad">
          {form}
          {notice}
        </div>
        <footer className="mt-foot">
          {messages}
          {tick}
          <div className="mt-two">
            {upload}
            {start}
          </div>
        </footer>
        {picker}
      </section>
    );
  return (
    <section className="page mt-page">
      <header className="mt-head">
        <Link to="/meetings" className="ibtn" aria-label={t('meetings.back')} title={t('meetings.back')}>
          <ArrowLeft aria-hidden="true" />
        </Link>
        <h2>{t('meetings.new.title')}</h2>
      </header>
      <div className="mt-cols">
        {form}
        {notice}
      </div>
      {picker}
    </section>
  );
}
