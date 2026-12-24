// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Người dự" as chips, and the box that adds or changes one person of the directory (v0.1.30).
import { Check, Plus, Trash2, X } from 'lucide-react';
import { type FormEvent, type ReactNode, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';

import { useDialogKeys } from '../learning/dialog';
import { confirm } from '../../ui/confirm';
import { Sheet, useAsk } from '../../ui/Sheet';
import { useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { createMember, deleteMember, listMembers, type Member, patchMember, type ZaloFriend } from './api';
import { meetingError, type Place } from './common';
import { forgetDraft, hasDraft, useDraft } from './drafts';
import { ZaloField } from './ZaloField';

interface FormBoxProps {
  title: string;
  /** Whether the form holds something that is not saved: then closing it by the cross, Esc and the like asks
   * first. Left out, a sheet looks at its fields itself. */
  unsaved?: boolean;
  onClose: () => void;
  children: ReactNode;
}

/** The box around a form: a sheet on a phone, a dialog on a computer. */
export function FormBox({ title, unsaved, onClose, children }: FormBoxProps) {
  const phone = usePhone();
  if (phone)
    return (
      <Sheet title={title} className="fold" unsaved={unsaved} onClose={onClose}>
        {children}
      </Sheet>
    );
  return (
    <DeskBox title={title} unsaved={unsaved} onClose={onClose}>
      {children}
    </DeskBox>
  );
}

function DeskBox({ title, unsaved = false, onClose, children }: FormBoxProps) {
  const { t } = useTranslation();
  const box = useRef<HTMLDivElement>(null);
  const ask = useAsk();
  async function leave() {
    // Esc belongs to what lies on top: a question, or a box that was opened from this one.
    if (document.querySelector('.cf-scrim') || [...document.querySelectorAll('.mt-dialog')].at(-1) !== box.current) return;
    if (!unsaved || (await ask())) onClose();
  }
  useDialogKeys(box, box, () => void leave());
  // Outside the page: a form that opens this box would otherwise hold a form inside a form.
  return createPortal(
    <div className="key-scrim">
      <div className="key-dialog mt-dialog" role="dialog" aria-modal="true" aria-label={title} ref={box} tabIndex={-1}>
        <div className="key-dialog-head">
          <h2>{title}</h2>
          <button type="button" className="ibtn" aria-label={t('meetings.close')} title={t('meetings.close')} onClick={() => void leave()}>
            <X aria-hidden="true" />
          </button>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  );
}

export function MemberBox({
  member,
  projects,
  onClose: closed,
  onSaved: saved,
}: {
  /** null adds someone new. */
  member: Member | null;
  projects: readonly Place[];
  onClose: () => void;
  onSaved: (member: Member | null) => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const key = `meetings.member.${member?.id ?? 'new'}`;
  const [name, setName] = useDraft(`${key}.name`, member?.name ?? '');
  const [role, setRole] = useDraft(`${key}.role`, member?.role ?? '');
  const [email, setEmail] = useDraft(`${key}.email`, member?.email ?? '');
  const [zalo, setZalo] = useDraft<ZaloFriend | null>(`${key}.zalo`, member?.zalo ?? null);
  const [chosen, setChosen] = useDraft<readonly string[]>(`${key}.projects`, member?.project_ids ?? []);
  const [error, setError] = useKeptNote<string | null>(`${key}.error`, null);
  const [busy, setBusy] = useState(false);
  const [all, setAll] = useState<readonly Member[]>([]);
  useEffect(() => {
    let active = true;
    listMembers()
      .then((rows) => {
        if (active) setAll(rows);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);
  const address = email.trim().toLowerCase();
  /** Someone else who gets what is sent to the same address. */
  const twin = all.find(
    (m) => m.id !== member?.id && ((address !== '' && m.email.toLowerCase() === address) || (zalo !== null && m.zalo?.id === zalo.id && m.zalo.account === zalo.account)),
  );
  const onClose = () => {
    forgetDraft(key);
    closed();
  };
  const onSaved = (who: Member | null) => {
    forgetDraft(key);
    saved(who);
  };

  async function run(work: () => Promise<Member | null>) {
    setBusy(true);
    setError(null);
    try {
      onSaved(await work());
    } catch (err) {
      setError(meetingError(err, t));
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    event.stopPropagation(); // not the form this box was opened from
    if (!name.trim() || busy) return;
    const body = { name: name.trim(), role: role.trim(), email: email.trim(), project_ids: [...chosen], zalo };
    void run(() => (member ? patchMember(member.id, body) : createMember(body)));
  }

  async function remove(who: Member) {
    const agreed = await confirm({
      title: t('meetings.members.deleteTitle', { name: who.name }),
      body: t('meetings.members.deleteText'),
      confirmLabel: t('meetings.delete.confirm'),
      tone: 'danger',
    });
    if (agreed) await run(() => deleteMember(who.id).then(() => null));
  }

  return (
    <FormBox title={member ? t('meetings.members.edit') : t('meetings.members.add')} unsaved={hasDraft(key)} onClose={onClose}>
      <form className={phone ? 'ph-form' : 'mt-form'} onSubmit={submit}>
        <label className="field">
          <span>{t('meetings.members.name')}</span>
          <input required maxLength={120} autoFocus autoComplete="off" value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="field">
          <span>{t('meetings.members.role')}</span>
          <input maxLength={120} autoComplete="off" value={role} onChange={(e) => setRole(e.target.value)} />
        </label>
        <label className="field">
          <span>{t('meetings.members.email')}</span>
          <input type="email" maxLength={254} autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <ZaloField id={`${key}.friend`} value={zalo} name={name} onChange={setZalo} />
        {twin && (
          <p className="note-warn" role="status">
            {t('meetings.members.twin', { name: twin.name })}
          </p>
        )}
        {projects.length > 0 && (
          <div className="mt-field" role="group" aria-label={t('meetings.members.projects')}>
            <span>{t('meetings.members.projects')}</span>
            <Toggles items={projects} chosen={chosen} onChange={setChosen} />
          </div>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="mt-form-end">
          {member && (
            <button type="button" className="secondary danger" disabled={busy} onClick={() => void remove(member)}>
              <Trash2 aria-hidden="true" />
              {phone ? t('meetings.delete.confirm') : t('meetings.members.delete')}
            </button>
          )}
          <span className="spacer" />
          <button type="button" className="secondary" onClick={onClose}>
            {t('common.cancel')}
          </button>
          <button type="submit" disabled={busy || !name.trim()}>
            {t('meetings.save')}
          </button>
        </div>
      </form>
    </FormBox>
  );
}

/** Chips that are each on or off. */
export function Toggles({
  items,
  chosen,
  onChange,
  onAdd,
}: {
  items: readonly Place[];
  chosen: readonly string[];
  onChange: (chosen: readonly string[]) => void;
  onAdd?: () => void;
}) {
  const { t } = useTranslation();
  return (
    <div className="chips mt-chips">
      {items.map(({ id, name }) => {
        const on = chosen.includes(id);
        return (
          <button key={id} type="button" aria-pressed={on} onClick={() => onChange(on ? chosen.filter((x) => x !== id) : [...chosen, id])}>
            {on && <Check aria-hidden="true" />}
            {name}
          </button>
        );
      })}
      {onAdd && (
        <button type="button" aria-haspopup="dialog" onClick={onAdd}>
          <Plus aria-hidden="true" />
          {t('meetings.new.addPerson')}
        </button>
      )}
    </div>
  );
}
