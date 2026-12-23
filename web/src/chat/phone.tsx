// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// What the chat screens share on a phone (v0.1.29): the rows of "⋯" for one conversation, used by the
// top bar, by the list of chats and by an assistant's history. The same actions as the "..." menu of a
// computer (RowMenu); renaming, choosing a project and naming a new one open in a sheet of their own.
import {
  Archive,
  ArchiveRestore,
  Download,
  Folder,
  FolderInput,
  FolderMinus,
  FolderPlus,
  Mail,
  MailOpen,
  MoreHorizontal,
  Pencil,
  Pin,
  PinOff,
  Trash2,
} from 'lucide-react';
import { type HTMLAttributes, type ReactNode, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { Conversation } from '../api';
import type { Project } from '../features/projects/api';
import { confirm } from '../ui/confirm';
import { formatDayMonth, formatTime, sameDay } from '../ui/datetime';
import { ActionSheet, Sheet, type SheetEntry } from '../ui/Sheet';
import type { RowAction } from './RowMenu';

interface Options {
  projects: readonly Project[];
  /** Eve is answering: a chat cannot change project now. */
  busy: boolean;
  onAction: (chat: Conversation, action: Exclude<RowAction, { type: 'rename' }>) => void;
  onRename: (chat: Conversation, title: string) => void;
}

/** ``rows(chat)`` for a "⋯" sheet; ``sheets`` must be drawn by the caller, outside that sheet. */
export function useChatRows({ projects, busy, onAction, onRename }: Options): {
  rows: (chat: Conversation) => SheetEntry[];
  sheets: ReactNode;
} {
  const { t } = useTranslation();
  const [open, setOpen] = useState<{ chat: Conversation; view: 'rename' | 'move' | 'newProject' } | null>(null);
  const close = () => setOpen(null);

  function rows(chat: Conversation): SheetEntry[] {
    const title = chat.title || t('chat.untitled');
    const remove: SheetEntry = {
      icon: Trash2,
      label: t(chat.archived ? 'chat.menu.deleteForever' : 'chat.menu.delete'),
      danger: true,
      onSelect: () =>
        void confirm({
          body: t('chat.menu.deleteAsk', { title }),
          confirmLabel: t('chat.menu.deleteForever'),
          tone: 'danger',
        }).then((ok) => {
          if (ok) onAction(chat, { type: 'delete' });
        }),
    };
    const keep: SheetEntry = {
      icon: Download,
      label: t('chat.menu.export'),
      onSelect: () => onAction(chat, { type: 'export' }),
    };
    if (chat.archived) {
      return [
        { icon: ArchiveRestore, label: t('chat.menu.restore'), onSelect: () => onAction(chat, { type: 'restore' }) },
        keep,
        '-',
        remove,
      ];
    }
    return [
      {
        icon: chat.pinned ? PinOff : Pin,
        label: t(chat.pinned ? 'chat.menu.unpin' : 'chat.menu.pin'),
        onSelect: () => onAction(chat, { type: 'pin' }),
      },
      { icon: Pencil, label: t('chat.rename'), onSelect: () => setOpen({ chat, view: 'rename' }) },
      {
        icon: FolderInput,
        label: t('chat.menu.move'),
        sub: projects.find((p) => p.id === chat.project_id)?.name,
        disabled: busy,
        onSelect: () => setOpen({ chat, view: 'move' }),
      },
      {
        icon: chat.unread ? MailOpen : Mail,
        label: t(chat.unread ? 'chat.menu.read' : 'chat.menu.unread'),
        onSelect: () => onAction(chat, { type: chat.unread ? 'read' : 'unread' }),
      },
      keep,
      { icon: Archive, label: t('chat.menu.archive'), onSelect: () => onAction(chat, { type: 'archive' }) },
      '-',
      remove,
    ];
  }

  let sheets: ReactNode = null;
  if (open?.view === 'move') {
    const { chat } = open;
    sheets = (
      <ActionSheet
        title={t('chat.menu.move')}
        onClose={close}
        items={[
          ...projects.map((p) => ({
            id: p.id,
            icon: Folder,
            label: p.name,
            checked: p.id === chat.project_id,
            onSelect: () => {
              if (p.id !== chat.project_id) onAction(chat, { type: 'move', projectId: p.id });
            },
          })),
          ...(chat.project_id
            ? [
                {
                  id: 'none',
                  icon: FolderMinus,
                  label: t('chat.move.none'),
                  onSelect: () => onAction(chat, { type: 'move', projectId: null }),
                },
              ]
            : []),
          { id: 'new', icon: FolderPlus, label: t('chat.menu.newProject'), stay: true, onSelect: () => setOpen({ chat, view: 'newProject' }) },
        ]}
      />
    );
  } else if (open) {
    const { chat, view } = open;
    const naming = view === 'newProject';
    sheets = (
      <NameSheet
        key={view}
        title={t(naming ? 'chat.menu.newProject' : 'chat.rename')}
        label={t(naming ? 'chat.scope.nameLabel' : 'chat.renameLabel')}
        placeholder={naming ? t('chat.scope.namePlaceholder') : undefined}
        start={naming ? '' : chat.title}
        max={naming ? 120 : 200}
        action={t(naming ? 'chat.scope.createSave' : 'chat.menu.save')}
        onClose={close}
        onSave={(name) => {
          close();
          if (naming) onAction(chat, { type: 'newProject', name });
          else if (name !== chat.title) onRename(chat, name);
        }}
      />
    );
  }
  return { rows, sheets };
}

/** One name to type, with its button. */
export function NameSheet({
  title,
  label,
  placeholder,
  start,
  max,
  action,
  error,
  onSave,
  onClose,
}: {
  title: string;
  label: string;
  placeholder?: string;
  start: string;
  max: number;
  action: string;
  /** Why the name was not taken. */
  error?: string | null;
  onSave: (name: string) => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const [value, setValue] = useState(start);
  return (
    <Sheet title={title} className="fold" onClose={onClose}>
      <form
        className="ph-form"
        onSubmit={(event) => {
          event.preventDefault();
          const name = value.trim();
          if (name) onSave(name);
        }}
      >
        <input
          aria-label={label}
          value={value}
          maxLength={max}
          placeholder={placeholder}
          autoFocus
          autoComplete="off"
          onFocus={(event) => event.currentTarget.select()}
          onChange={(event) => setValue(event.target.value)}
        />
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="ph-form-end">
          <button type="button" className="secondary" onClick={onClose}>
            {t('common.cancel')}
          </button>
          <button type="submit" disabled={!value.trim()}>
            {action}
          </button>
        </div>
      </form>
    </Sheet>
  );
}

/** One conversation of a list in a sheet: its name, when, and "⋯" (also by a long press). */
export function PhoneChatRow({
  chat,
  active,
  now = new Date(),
  project,
  disabled = false,
  onOpen,
  onMenu,
  press,
}: {
  chat: Conversation;
  active: boolean;
  now?: Date;
  project?: string;
  disabled?: boolean;
  onOpen: () => void;
  onMenu: () => void;
  press: HTMLAttributes<HTMLLIElement>;
}) {
  const { t } = useTranslation();
  const title = chat.title || t('chat.untitled');
  return (
    <li className={`ph-li plain${active ? ' on' : ''}`} {...press}>
      <button type="button" className="ph-main" aria-current={active ? 'true' : undefined} disabled={disabled} onClick={onOpen}>
        <b className={chat.unread ? 'strong' : undefined}>
          {chat.unread && <span className="visually-hidden">{t('chat.menu.unreadDot')} </span>}
          {title}
        </b>
        {project && <small>{project}</small>}
      </button>
      {chat.unread && <span className="ph-dot brand" aria-hidden="true" />}
      <time dateTime={chat.updated_at}>{sameDay(chat.updated_at, now) ? formatTime(chat.updated_at) : formatDayMonth(chat.updated_at)}</time>
      <button type="button" className="pb-ib quiet" aria-haspopup="dialog" aria-label={t('chat.menu.more', { title })} onClick={onMenu}>
        <MoreHorizontal aria-hidden="true" />
      </button>
    </li>
  );
}
