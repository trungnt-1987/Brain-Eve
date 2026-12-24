// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Picture and display name of the account (M12 D2-31, owner 03/12). A press on the picture or
// the name in the account card opens a small menu: change the picture (straight to the file
// picker), remove it, or edit the display name. "Sửa thông tin", next to "Đổi mật khẩu", opens
// the same dialog with both. The picture is cropped and scaled in the browser (avatarImage.ts)
// and kept by the server in its own folder.
import { ImageUp, Pencil, Trash2, UserPen, X } from 'lucide-react';
import { type FormEvent, useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import type { TFunction } from 'i18next';

import { useLeave } from '../../ui/Sheet';
import { useKept, useKeptAnswer, useKeptNote } from '../../ui/useKept';
import { ApiError, type SessionInfo } from '../../api';
import { shownName, UserAvatar } from '../../shell/UserAvatar';
import { useDialogKeys } from '../learning/dialog';
import { AVATAR_TYPES, AvatarFileError, toAvatarPng } from './avatarImage';
import { removeAvatar, saveProfile, uploadAvatar } from './settingsApi';
import './i18n';

const NAME_MAX = 60;

export type ProfileStatus = { ok: boolean; text: string } | null;

function errorText(err: unknown, t: TFunction): string {
  if (err instanceof AvatarFileError) return t(`settings.profile.error.${err.reason}`);
  if (err instanceof ApiError && ['invalid_avatar', 'invalid_display_name'].includes(err.code)) {
    return t(`settings.profile.error.${err.code}`);
  }
  return t('settings.profile.error.generic');
}

interface WhoProps {
  session: SessionInfo;
  onSessionChange: (session: SessionInfo) => void;
  onStatus: (status: ProfileStatus) => void;
  onEdit: () => void;
}

/** The picture and name in the account card: a button that opens the profile menu. */
export function ProfileWho({ session, onSessionChange, onStatus, onEdit }: WhoProps) {
  const { t } = useTranslation();
  const id = useId();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const name = shownName(session);

  // Close on a press outside or Esc; the focus goes back to the button after Esc.
  useEffect(() => {
    if (!open) return;
    const away = (event: PointerEvent) => {
      if (!wrap.current?.contains(event.target as Node)) setOpen(false);
    };
    const keys = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false);
        button.current?.focus();
      }
    };
    document.addEventListener('pointerdown', away);
    document.addEventListener('keydown', keys);
    wrap.current?.querySelector<HTMLElement>('[role="menuitem"]')?.focus();
    return () => {
      document.removeEventListener('pointerdown', away);
      document.removeEventListener('keydown', keys);
    };
  }, [open]);

  async function act(work: () => Promise<SessionInfo>, done: string) {
    setOpen(false);
    setBusy(true);
    onStatus(null);
    try {
      onSessionChange(await work());
      onStatus({ ok: true, text: done });
    } catch (err) {
      onStatus({ ok: false, text: errorText(err, t) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="acct-who" ref={wrap}>
      <button
        ref={button}
        type="button"
        className="acct-who-btn"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? `${id}-menu` : undefined}
        title={t('settings.profile.menu')}
        disabled={busy}
        onClick={() => setOpen((v) => !v)}
      >
        <UserAvatar session={session} className="acct-avatar" />
        <span className="acct-name">
          <b id="acct-who">{name}</b>
          {session.display_name ? <small>{session.username}</small> : null}
        </span>
        <span className="visually-hidden"> · {t('settings.profile.menu')}</span>
      </button>
      {open && (
        <div className="acct-menu" role="menu" id={`${id}-menu`} aria-label={t('settings.profile.menu')}>
          <button type="button" role="menuitem" onClick={() => picker.current?.click()}>
            <ImageUp aria-hidden="true" />
            {t('settings.profile.change')}
          </button>
          {session.avatar_url && (
            <button type="button" role="menuitem" onClick={() => void act(removeAvatar, t('settings.profile.removed'))}>
              <Trash2 aria-hidden="true" />
              {t('settings.profile.remove')}
            </button>
          )}
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setOpen(false);
              onEdit();
            }}
          >
            <Pencil aria-hidden="true" />
            {t('settings.profile.rename')}
          </button>
        </div>
      )}
      <input
        ref={picker}
        type="file"
        accept={AVATAR_TYPES}
        hidden
        data-testid="avatar-picker"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = '';
          if (file) void act(async () => uploadAvatar(await toAvatarPng(file)), t('settings.profile.changed'));
        }}
      />
    </div>
  );
}

/** "Sửa thông tin" in the account card. */
export function ProfileButton({ onEdit }: { onEdit: () => void }) {
  const { t } = useTranslation();
  return (
    <button type="button" className="secondary" onClick={onEdit}>
      <UserPen aria-hidden="true" />
      {t('settings.profile.open')}
    </button>
  );
}

interface DialogProps {
  session: SessionInfo;
  onClose: () => void;
  onSaved: (session: SessionInfo, text: string) => void;
}

/** The dialog: picture (pick or remove) and display name, saved together. */
export function ProfileDialog({ session, onClose, onSaved }: DialogProps) {
  const { t } = useTranslation();
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const first = useRef<HTMLInputElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const [name, setName] = useKept('profile.name', session.display_name ?? '');
  // undefined = keep the picture, null = remove it, Blob = the new one.
  const [picture, setPicture] = useKept<Blob | null | undefined>('profile.picture', undefined);
  const [preview, setPreview] = useKeptAnswer<string | null>('profile.preview', null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>('profile.name.error', null);

  const leave = useLeave(name !== (session.display_name ?? '') || picture !== undefined, onClose);
  useDialogKeys(box, first, () => {
    if (!busy) leave();
  });

  // The preview is a data: URL: the app's CSP allows data: images but not blob: ones.
  function choose(next: Blob | null) {
    setPicture(next);
    setPreview(null);
    if (!next) return;
    const reader = new FileReader();
    reader.onload = () => setPreview(typeof reader.result === 'string' ? reader.result : null);
    reader.readAsDataURL(next);
  }

  const shown: SessionInfo = {
    ...session,
    display_name: name,
    avatar_url: picture === undefined ? session.avatar_url : preview,
  };
  const hasPicture = picture === undefined ? Boolean(session.avatar_url) : picture !== null;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      let next = session;
      if (picture instanceof Blob) next = await uploadAvatar(picture);
      else if (picture === null) next = await removeAvatar();
      if (name.trim() !== (session.display_name ?? '')) next = await saveProfile(name.trim());
      onSaved(next, t('settings.profile.saved'));
    } catch (err) {
      setError(errorText(err, t));
    } finally {
      setBusy(false);
    }
  }

  return createPortal(
    <div
      className="key-scrim pw-scrim"
      onPointerDown={(event) => {
        if (event.target === event.currentTarget && !busy) leave();
      }}
    >
      <div className="key-dialog pw-dialog" role="dialog" aria-modal="true" aria-labelledby={`${id}-t`} ref={box} tabIndex={-1}>
        <div className="key-dialog-head">
          <h2 id={`${id}-t`}>
            <UserPen aria-hidden="true" />
            {t('settings.profile.open')}
          </h2>
          <button type="button" className="icon-btn" onClick={onClose} disabled={busy} aria-label={t('settings.profile.cancel')}>
            <X aria-hidden="true" />
          </button>
        </div>
        <div className="key-dialog-body pw-body">
        <form className="acct-form pw-form" onSubmit={submit} noValidate>
          <div className="prof-pic">
            <UserAvatar session={shown} className="acct-avatar prof-avatar" />
            <div className="acct-actions">
              <button type="button" className="secondary" disabled={busy} onClick={() => picker.current?.click()}>
                <ImageUp aria-hidden="true" />
                {t('settings.profile.pick')}
              </button>
              {hasPicture && (
                <button type="button" className="secondary" disabled={busy} onClick={() => choose(null)}>
                  <Trash2 aria-hidden="true" />
                  {t('settings.profile.remove')}
                </button>
              )}
            </div>
            <input
              ref={picker}
              type="file"
              accept={AVATAR_TYPES}
              hidden
              data-testid="avatar-dialog-picker"
              onChange={(event) => {
                const file = event.target.files?.[0];
                event.target.value = '';
                if (!file) return;
                setError(null);
                toAvatarPng(file).then(choose, (err: unknown) => setError(errorText(err, t)));
              }}
            />
          </div>
          <p className="muted small">{t('settings.profile.pictureHelp')}</p>
          <label>
            {t('settings.profile.name')}
            <input
              ref={first}
              type="text"
              autoComplete="name"
              maxLength={NAME_MAX}
              value={name}
              placeholder={session.username}
              aria-describedby={`${id}-help`}
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          <p className="muted small" id={`${id}-help`}>
            {t('settings.profile.nameHelp', { username: session.username })}
          </p>
          {error && (
            <p role="alert" className="acct-warn">
              {error}
            </p>
          )}
          <div className="acct-actions">
            <button type="submit" disabled={busy}>
              {busy ? t('settings.profile.saving') : t('settings.profile.save')}
            </button>
            <button type="button" className="secondary" onClick={onClose} disabled={busy}>
              {t('settings.profile.cancel')}
            </button>
          </div>
        </form>
        </div>
      </div>
    </div>,
    document.body,
  );
}
