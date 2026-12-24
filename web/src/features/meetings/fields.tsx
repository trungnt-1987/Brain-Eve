// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// What a meeting is about: its name, place, kind and people (v0.1.30). The new meeting fills it in, the
// boxes of a kept meeting change parts of it.
import { FolderLock, Globe } from 'lucide-react';
import { type FormEvent, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { fromField, toField } from '../../ui/datetime';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { KINDS, listMembers, type Meeting, type MeetingKind, type MeetingPatch, type Member, nameAmong, patchMeeting } from './api';
import { meetingError, type Place } from './common';
import { forgetDraft, hasDraft, useDraft } from './drafts';
import { FormBox, MemberBox, Toggles } from './MemberBox';

export function PlaceField({
  value,
  projects,
  onChange,
}: {
  value: string | null;
  projects: readonly Place[];
  onChange: (projectId: string | null) => void;
}) {
  const { t } = useTranslation();
  // Kept apart from the choice: "Một dự án" can be on before there is a project to choose.
  const [own, setOwn] = useKept('meetings.place.own', value !== null);
  const first = projects[0]?.id ?? null;
  const known = projects.some((p) => p.id === value);
  return (
    <div className="mt-field" role="group" aria-label={t('meetings.new.place')}>
      <span>{t('meetings.new.place')}</span>
      <div className="mt-places">
        <button
          type="button"
          aria-pressed={!own}
          onClick={() => {
            setOwn(false);
            onChange(null);
          }}
        >
          <Globe aria-hidden="true" />
          {t('meetings.common')}
        </button>
        <button
          type="button"
          aria-pressed={own}
          onClick={() => {
            setOwn(true);
            onChange(known ? value : first);
          }}
        >
          <FolderLock aria-hidden="true" />
          {t('meetings.oneProject')}
        </button>
      </div>
      {own &&
        (projects.length > 0 ? (
          <select aria-label={t('meetings.new.project')} value={known && value ? value : ''} onChange={(e) => onChange(e.target.value)}>
            {!known && <option value="">{t('meetings.new.project')}</option>}
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        ) : (
          <p className="muted small">{t('meetings.new.noProject')}</p>
        ))}
    </div>
  );
}

/** When the meeting was held. */
export function HeldField({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const { t } = useTranslation();
  return (
    <label className="field">
      <span>{t('meetings.new.held')}</span>
      <input type="datetime-local" required min="2000-01-02T00:00" value={value} onChange={(e) => onChange(e.target.value)} />
    </label>
  );
}

export function KindField({ value, onChange }: { value: MeetingKind; onChange: (kind: MeetingKind) => void }) {
  const { t } = useTranslation();
  return (
    <div className="mt-field" role="group" aria-label={t('meetings.new.kind')}>
      <span>{t('meetings.new.kind')}</span>
      <div className="chips mt-chips">
        {KINDS.map((kind) => (
          <button key={kind} type="button" aria-pressed={value === kind} onClick={() => onChange(kind)}>
            {t(`meetings.kinds.${kind}`)}
          </button>
        ))}
      </div>
    </div>
  );
}

export function PeopleField({
  value,
  projectId,
  projects,
  onChange,
}: {
  value: readonly string[];
  projectId: string | null;
  projects: readonly Place[];
  onChange: (ids: readonly string[]) => void;
}) {
  const { t } = useTranslation();
  const [members, setMembers] = useState<readonly Member[] | null>(null);
  const [adding, setAdding] = useKept('meetings.people.adding', false);
  // Chosen before and removed from the directory since: nothing here could take them out again.
  const missing = members !== null && value.some((id) => !members.some((m) => m.id === id));
  useEffect(() => {
    if (missing) onChange(value.filter((id) => members.some((m) => m.id === id)));
  }, [missing, members, value, onChange]);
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
  // The people of the project come first; the whole directory stays within reach.
  const inside = (m: Member) => (projectId !== null && m.project_ids.includes(projectId) ? 0 : 1);
  const sorted = [...(members ?? [])].sort((a, b) => inside(a) - inside(b));
  return (
    <div className="mt-field" role="group" aria-label={t('meetings.new.people')}>
      <span>{t('meetings.new.people')}</span>
      {members?.length === 0 && <p className="muted small">{t('meetings.new.noPeople')}</p>}
      <Toggles items={sorted.map((m) => ({ id: m.id, name: nameAmong(m, sorted) }))} chosen={value} onChange={onChange} onAdd={() => setAdding(true)} />
      {adding && (
        <MemberBox
          member={null}
          projects={projects}
          onClose={() => setAdding(false)}
          onSaved={(member) => {
            setAdding(false);
            if (!member) return;
            // Never a list of this one alone: everybody else chosen would look removed.
            if (members) setMembers([...members, member]);
            else void listMembers().then(setMembers, () => undefined);
            onChange([...value, member.id]);
          }}
        />
      )}
    </div>
  );
}

/** Save a change and close, or say why not. */
function useSave(meeting: Meeting, key: string, onSaved: (meeting: Meeting) => void) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>(`${key}.error`, null);
  async function save(patch: MeetingPatch) {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      onSaved(await patchMeeting(meeting.id, patch));
    } catch (err) {
      setError(meetingError(err, t));
      setBusy(false);
    }
  }
  return { busy, error, save };
}

interface BoxProps {
  meeting: Meeting;
  projects: readonly Place[];
  onClose: () => void;
  onSaved: (meeting: Meeting) => void;
}

function Ends({ busy, error, label, disabled = false, onClose }: { busy: boolean; error: string | null; label: string; disabled?: boolean; onClose: () => void }) {
  const { t } = useTranslation();
  return (
    <>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="mt-form-end">
        <span className="spacer" />
        <button type="button" className="secondary" onClick={onClose}>
          {t('common.cancel')}
        </button>
        <button type="submit" disabled={busy || disabled}>
          {label}
        </button>
      </div>
    </>
  );
}

export function EditBox({ meeting, projects, onClose: closed, onSaved }: BoxProps) {
  const { t } = useTranslation();
  const phone = usePhone();
  const key = `meetings.edit.${meeting.id}`;
  const [title, setTitle] = useDraft(`${key}.title`, meeting.title);
  const [kind, setKind] = useDraft<MeetingKind>(`${key}.kind`, meeting.kind);
  const [people, setPeople] = useDraft<readonly string[]>(`${key}.people`, () =>
    meeting.attendees.flatMap((a) => (a.member_id === null ? [] : [a.member_id])),
  );
  const before = toField(meeting.started_at);
  const [held, setHeld] = useDraft(`${key}.held`, before);
  const onClose = () => {
    forgetDraft(key);
    closed();
  };
  const { busy, error, save } = useSave(meeting, key, (next) => {
    forgetDraft(key);
    onSaved(next);
  });
  // The field knows no seconds: a time that was not touched is not sent.
  const at = held === before ? undefined : (fromField(held) ?? undefined);
  return (
    <FormBox title={t('meetings.menu.edit')} unsaved={hasDraft(key)} onClose={onClose}>
      <form
        className={phone ? 'ph-form' : 'mt-form'}
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          if (title.trim()) void save({ title: title.trim(), kind, member_ids: [...people], ...(at && { started_at: at }) });
        }}
      >
        <label className="field">
          <span>{t('meetings.new.name')}</span>
          <input required maxLength={200} autoComplete="off" value={title} onChange={(e) => setTitle(e.target.value)} />
        </label>
        {/* Until it is over it is now. */}
        {meeting.status !== 'recording' && meeting.status !== 'uploading' && <HeldField value={held} onChange={setHeld} />}
        <KindField value={kind} onChange={setKind} />
        <PeopleField value={people} projectId={meeting.project_id} projects={projects} onChange={setPeople} />
        <Ends busy={busy} error={error} label={t('meetings.save')} disabled={!title.trim()} onClose={onClose} />
      </form>
    </FormBox>
  );
}

export function MoveBox({ meeting, projects, onClose, onSaved }: BoxProps) {
  const { t } = useTranslation();
  const phone = usePhone();
  const key = `meetings.move.${meeting.id}`;
  const [place, setPlace] = useKept<string | null>(`${key}.place`, meeting.project_id);
  const { busy, error, save } = useSave(meeting, key, onSaved);
  return (
    <FormBox title={t('meetings.menu.move')} onClose={onClose}>
      <form
        className={phone ? 'ph-form' : 'mt-form'}
        onSubmit={(event) => {
          event.preventDefault();
          void save({ project_id: place });
        }}
      >
        <p>{t('meetings.move.text')}</p>
        <PlaceField value={place} projects={projects} onChange={setPlace} />
        {place === null && meeting.project_id !== null && <p className="note-warn">{t('meetings.move.warn')}</p>}
        <Ends busy={busy} error={error} label={t('meetings.move.submit')} disabled={place === meeting.project_id} onClose={onClose} />
      </form>
    </FormBox>
  );
}
