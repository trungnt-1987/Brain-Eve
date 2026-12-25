// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Thành viên": the people who come to meetings (v0.1.30). One directory for all projects; nobody in it
// needs an account.
import { Pencil, Plus, UsersRound } from 'lucide-react';
import { useEffect, useReducer, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { fold } from '../../notes/search';
import { EmptyState } from '../../ui/EmptyState';
import { PhoneItem, usePart } from '../../ui/phoneKit';
import { useKept } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { listMembers, type Member } from './api';
import { meetingError, type Place } from './common';
import { MemberBox } from './MemberBox';

/** Two letters of the name, on a quiet circle. */
function Initials({ name }: { name: string }) {
  const words = name.trim().split(/\s+/);
  // By letter: an emoji is two characters long.
  const start = (word = '', count = 1) => Array.from(word).slice(0, count).join('');
  const letters = words.length > 1 ? start(words[0]) + start(words.at(-1)) : start(words[0], 2);
  return (
    <span className="mt-avatar" aria-hidden="true">
      {letters.toUpperCase()}
    </span>
  );
}

export function Members({
  projects,
  query,
  adding,
  setAdding,
}: {
  projects: readonly Place[];
  query: string;
  adding: boolean;
  setAdding: (on: boolean) => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [members, setMembers] = useState<readonly Member[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useKept<string | null>('meetings.member.open', null);
  const [version, reload] = useReducer((n: number) => n + 1, 0);

  useEffect(() => {
    let active = true;
    listMembers()
      .then((rows) => {
        if (!active) return;
        setMembers(rows);
        setError(null);
      })
      .catch((err: unknown) => {
        if (active) setError(meetingError(err, t));
      });
    return () => {
      active = false;
    };
  }, [version, t]);

  const wanted = fold(query.trim());
  const rows = (members ?? []).filter((m) => !wanted || fold(`${m.name} ${m.role} ${m.email} ${m.zalo?.name ?? ''}`).includes(wanted));
  const { part, more } = usePart(rows);
  const open = adding ? null : (members?.find((m) => m.id === editing) ?? null);
  const names = (m: Member) => projects.filter((p) => m.project_ids.includes(p.id)).map((p) => p.name).join(', ');
  const close = () => {
    setAdding(false);
    setEditing(null);
  };

  return (
    <>
      <p className="muted mt-intro">{t('meetings.members.intro')}</p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {members !== null &&
        rows.length === 0 &&
        (wanted || phone ? (
          <p className="ph-empty mt-none">{wanted ? t('meetings.noMatch') : t('meetings.members.empty')}</p>
        ) : (
          <EmptyState
            icon={UsersRound}
            title={t('meetings.members.empty')}
            action={
              <button type="button" onClick={() => setAdding(true)}>
                <Plus aria-hidden="true" />
                {t('meetings.members.add')}
              </button>
            }
          />
        ))}
      {rows.length > 0 &&
        (phone ? (
          <>
            <ul className="ph-list">
              {part.map((m) => (
                <PhoneItem
                  key={m.id}
                  mark={<Initials name={m.name} />}
                  title={m.name}
                  sub={[m.role, m.email || t('meetings.members.noEmail'), m.zalo && 'Zalo'].filter(Boolean).join(' · ')}
                  go
                  onOpen={() => setEditing(m.id)}
                />
              ))}
            </ul>
            {more}
          </>
        ) : (
          <>
            <ul className="mt-list">
              {part.map((m) => (
                <li key={m.id} className="mt-person">
                  <Initials name={m.name} />
                  <span>
                    <b>{m.name}</b>
                    <small>{m.role}</small>
                  </span>
                  <span className="mt-reach">
                    <span className={m.email ? undefined : 'muted'}>{m.email || t('meetings.members.noEmail')}</span>
                    {m.zalo && <small>Zalo: {m.zalo.name}</small>}
                  </span>
                  <span className="muted">{names(m)}</span>
                  <button
                    type="button"
                    className="ibtn"
                    aria-label={t('meetings.members.editOne', { name: m.name })}
                    title={t('meetings.members.editOne', { name: m.name })}
                    onClick={() => setEditing(m.id)}
                  >
                    <Pencil aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
            {more}
          </>
        ))}
      {(adding || open) && (
        <MemberBox
          key={open?.id ?? 'new'}
          member={open}
          projects={projects}
          onClose={close}
          onSaved={() => {
            close();
            reload();
          }}
        />
      )}
    </>
  );
}
