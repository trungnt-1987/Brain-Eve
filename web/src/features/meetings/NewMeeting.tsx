// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Cuộc họp mới" (v0.1.30): what the meeting is, the words to say before recording, then record here or
// send a recorded file. Nothing starts before everyone agreed.
import { ArrowLeft, FileAudio, Mic, Upload } from 'lucide-react';
import { type ChangeEvent, type FormEvent, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useSearchParams } from 'react-router';

import { PhoneHead } from '../../shell/phone/PhoneBar';
import { formatDateTime, fromField, toField } from '../../ui/datetime';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import i18n from '../../i18n';
import { createMeeting, fileHead, type MeetingKind, trashMeeting } from './api';
import { meetingError, megabytes, NO_PLACES, SOUND_FILES, useLimits, useProjects } from './common';
import { forgetDraft, useDraft } from './drafts';
import { HeldField, KindField, PeopleField, PlaceField } from './fields';
import { openMic, startLive, useLive } from './live';
import { FormBox } from './MemberBox';
import { sendFile } from './upload';

/** What was filled in stays when the page is left before anything was recorded or sent; opened from a
 * project it is a form of its own. */
const formOf = (project: string | null) => `meetings.new.${project ?? 'all'}`;

export function NewMeeting() {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const phone = usePhone();
  const projects = useProjects();
  const limits = useLimits();
  const live = useLive();
  const file = useRef<HTMLInputElement>(null);
  /** The name it has until the person gives it one. */
  const nameAt = (when: Date | string) => t('meetings.new.start_name', { when: formatDateTime(when) });
  const [unnamed] = useKept('meetings.new.unnamed', () => nameAt(new Date()), false);
  const key = formOf(params.get('project'));
  const [title, setTitle] = useDraft(`${key}.title`, unnamed);
  const [place, setPlace] = useDraft<string | null>(`${key}.place`, params.get('project'));
  const [kind, setKind] = useDraft<MeetingKind>(`${key}.kind`, 'project');
  const [people, setPeople] = useDraft<readonly string[]>(`${key}.people`, []);
  const [agreed, setAgreed] = useKept('meetings.new.agreed', false);
  const [error, setError] = useKeptNote<string | null>('meetings.new.error', null);
  /** The recording that was chosen, until it is sent. */
  const [chosen, setChosen] = useKept<File | null>('meetings.new.file', null, false);
  const [held, setHeld] = useKept('meetings.new.held', '');
  /** The time the file itself says. */
  const [guess, setGuess] = useKept('meetings.new.guess', '', false);
  const [busy, setBusy] = useState(false);

  const about = () => ({ title: title.trim(), kind, project_id: place, member_ids: [...people], consent: agreed });
  /** Chosen before and deleted since: another place has to be chosen. */
  const lost = place !== null && projects !== NO_PLACES && !projects.some((p) => p.id === place);
  const ready = agreed && title.trim() !== '' && !busy && !lost;
  /** A recording that is over holds nothing up. */
  const recording = live && !live.over ? live : null;

  async function work(run: () => Promise<string>) {
    setBusy(true);
    setError(null);
    try {
      const id = await run();
      forgetDraft(key);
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
    const next = event.target.files?.[0];
    event.target.value = '';
    if (!next) return;
    setError(null);
    if (next.size > limits.max_upload_bytes) {
      setError(t('meetings.errors.too_large_file', { size: megabytes(limits.max_upload_bytes, i18n.language) }));
      return;
    }
    if (next.size === 0) {
      setError(t('meetings.failed.reasons.unreadable'));
      return;
    }
    // A recorder writes the file when the meeting ends: the best guess there is for its day.
    setHeld(toField(next.lastModified));
    setGuess(toField(next.lastModified));
    setChosen(next);
  }

  function send(event: FormEvent, recording: File) {
    event.preventDefault();
    setChosen(null);
    void work(async () => {
      const head = await fileHead(recording);
      const heldAt = fromField(held);
      const upload = { name: recording.name.slice(-400), size: recording.size, head, ...(heldAt && { held_at: heldAt }) };
      const what = about();
      if (heldAt && what.title === unnamed) what.title = nameAt(heldAt);
      const meeting = await createMeeting({ ...what, upload });
      void sendFile(meeting, recording);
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
    <button type="button" className="mt-big" disabled={!ready || recording !== null} onClick={() => void record()}>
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
      {recording && (
        <p className="note-warn">
          {t('meetings.new.busy')} <Link to={`/meetings/${recording.meeting}`}>{t('meetings.new.openBusy')}</Link>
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
  const sending = chosen && (
    <FormBox title={t('meetings.new.upload')} unsaved={held !== guess} onClose={() => setChosen(null)}>
      <form className={phone ? 'ph-form' : 'mt-form'} onSubmit={(event) => send(event, chosen)}>
        <div className="mt-file">
          <FileAudio aria-hidden="true" />
          <span>
            <b>{chosen.name}</b>
            <small>{megabytes(chosen.size, i18n.language)}</small>
          </span>
        </div>
        <HeldField value={held} onChange={setHeld} />
        <div className="mt-form-end">
          <span className="spacer" />
          <button type="button" className="secondary" onClick={() => setChosen(null)}>
            {t('common.cancel')}
          </button>
          <button type="submit">
            <Upload aria-hidden="true" />
            {t('meetings.new.send')}
          </button>
        </div>
      </form>
    </FormBox>
  );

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
        {sending}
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
      {sending}
    </section>
  );
}
