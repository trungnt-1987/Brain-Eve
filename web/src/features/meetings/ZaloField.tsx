// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Zalo" of a member (v0.1.30, EVE-175): someone chosen from the friends of the owner's Zalo account, since
// Zalo finds nobody by a name that was typed.
import { Search, X } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { useKept } from '../../ui/useKept';
import { findOnZalo, type ZaloFound, type ZaloFriend } from './api';
import { meetingError } from './common';

const WAIT_MS = 300;

export function ZaloField({ id, value, name, onChange }: { id: string; value: ZaloFriend | null; name: string; onChange: (friend: ZaloFriend | null) => void }) {
  const { t } = useTranslation();
  const [open, setOpen] = useKept(`${id}.open`, false);
  const [query, setQuery] = useKept(`${id}.query`, '');
  const [account, setAccount] = useKept(`${id}.account`, '');
  const [found, setFound] = useState<ZaloFound | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    let active = true;
    const timer = window.setTimeout(
      () =>
        void findOnZalo(account, query.trim())
          .then((next) => {
            if (!active) return;
            setFound(next);
            setError(null);
            const first = next.accounts.find((a) => a.ready);
            if (!account && first) setAccount(first.id);
          })
          .catch((err: unknown) => {
            if (active) setError(meetingError(err, t));
          }),
      account ? WAIT_MS : 0,
    );
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [open, account, query, setAccount, t]);

  const label = t('meetings.members.zalo');
  if (!open)
    return (
      <div className="mt-field" role="group" aria-label={label}>
        <span>{label}</span>
        <div className="mt-zalo">
          {value && <b>{value.name}</b>}
          <button
            type="button"
            className="secondary"
            onClick={() => {
              if (!value) setQuery(name.trim());
              setOpen(true);
            }}
          >
            <Search aria-hidden="true" />
            {t(value ? 'meetings.members.zaloOther' : 'meetings.members.zaloPick')}
          </button>
          {value && (
            <button type="button" className="ibtn" aria-label={t('meetings.members.zaloDrop')} title={t('meetings.members.zaloDrop')} onClick={() => onChange(null)}>
              <X aria-hidden="true" />
            </button>
          )}
        </div>
      </div>
    );
  const ready = found?.accounts.filter((a) => a.ready) ?? [];
  return (
    <div className="mt-field" role="group" aria-label={label}>
      <span>{label}</span>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {found && ready.length === 0 ? (
        <p className="muted small">
          {t('meetings.send.zaloOff')} <Link to="/channels">{t('meetings.send.openZalo')}</Link>
        </p>
      ) : (
        <>
          {ready.length > 1 && (
            <select aria-label={t('meetings.members.zaloAccount')} value={account} onChange={(e) => setAccount(e.target.value)}>
              {ready.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </select>
          )}
          <input
            type="search"
            autoFocus
            maxLength={100}
            autoComplete="off"
            aria-label={t('meetings.members.zaloSearch')}
            placeholder={t('meetings.members.zaloSearch')}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') e.preventDefault(); // it searches by itself and must not save the form
            }}
          />
          {found && account && found.friends.length === 0 && <p className="muted small">{t('meetings.members.zaloNobody')}</p>}
          {found && found.friends.length > 0 && (
            <ul className="mt-friends">
              {found.friends.map((friend) => (
                <li key={friend.id}>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => {
                      onChange(friend);
                      setOpen(false);
                    }}
                  >
                    {friend.name}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      <button type="button" className="btn-link" onClick={() => setOpen(false)}>
        {t('meetings.members.zaloClose')}
      </button>
    </div>
  );
}
