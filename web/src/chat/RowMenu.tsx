// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The "..." menu of a chat row, after the history menu of ma_nguon-mau (feedback 26/11): pin,
// move into a project, rename, export as .md, mark read or unread, archive and delete. It is
// drawn on the page body so the scrolling list cannot clip it, and is a sheet at the bottom of
// the screen on a phone. Delete asks inside the menu and offers Archive as the gentler choice.
import {
  Archive,
  ArchiveRestore,
  Check,
  ChevronLeft,
  ChevronRight,
  Download,
  Folder,
  FolderInput,
  FolderMinus,
  FolderPlus,
  Mail,
  MailOpen,
  Pencil,
  Pin,
  PinOff,
  Trash2,
} from 'lucide-react';
import {
  type FormEvent,
  type KeyboardEvent,
  type ReactNode,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';

import type { Conversation } from '../api';
import type { Project } from '../features/projects/api';

export type RowAction =
  | { type: 'pin' }
  | { type: 'move'; projectId: string | null }
  | { type: 'newProject'; name: string }
  | { type: 'rename' }
  | { type: 'export' }
  | { type: 'unread' }
  | { type: 'read' }
  | { type: 'archive' }
  | { type: 'restore' }
  | { type: 'delete' };

/** Where the menu opens: under a button (its right edge) or at the pointer. */
export interface MenuAt {
  x: number;
  y: number;
  /** The menu's bottom edge when there is no room under ``y``. */
  above: number;
  /** Open leftwards from ``x`` (under the "..." button at the right of the row). */
  alignRight: boolean;
}

type View = 'main' | 'move' | 'newProject' | 'delete';

interface Props {
  chat: Conversation;
  at: MenuAt;
  projects: Project[];
  /** Eve is answering: a chat cannot change project now. */
  busy: boolean;
  /** False: this chat can never be in a project (Eve Core, a workflow), so no "move". */
  canMove?: boolean;
  onAction: (action: RowAction) => void;
  /** ``restoreFocus``: put the focus back on the "..." button. */
  onClose: (restoreFocus: boolean) => void;
}

const ITEMS = '[role^="menuitem"]:not(:disabled)';
const GAP = 8;

export function RowMenu({ chat, at, projects, busy, canMove = true, onAction, onClose }: Props) {
  const { t } = useTranslation();
  const [view, setView] = useState<View>('main');
  const [name, setName] = useState('');
  const box = useRef<HTMLDivElement | null>(null);
  const title = chat.title || t('chat.untitled');
  const archived = Boolean(chat.archived);

  // Keep the menu inside the window; the phone sheet ignores these (CSS).
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const width = el.offsetWidth;
    const height = el.offsetHeight;
    const left = Math.min(
      Math.max(GAP, at.alignRight ? at.x - width : at.x),
      Math.max(GAP, window.innerWidth - width - GAP),
    );
    const top = at.y + height > window.innerHeight - GAP ? Math.max(GAP, at.above - height) : at.y;
    el.style.left = `${left}px`;
    el.style.top = `${top}px`;
  }, [at, view]);

  // The first item takes the focus, also after switching to a sub-view.
  useEffect(() => {
    box.current?.querySelector<HTMLElement>(`input, ${ITEMS}`)?.focus();
  }, [view]);

  // A press outside, a resize or the list scrolling closes it.
  useEffect(() => {
    const outside = (event: Event) => {
      if (box.current && event.target instanceof Node && box.current.contains(event.target)) return;
      onClose(false);
    };
    const closeNow = () => onClose(false);
    document.addEventListener('pointerdown', outside, true);
    document.addEventListener('scroll', outside, true);
    window.addEventListener('resize', closeNow);
    return () => {
      document.removeEventListener('pointerdown', outside, true);
      document.removeEventListener('scroll', outside, true);
      window.removeEventListener('resize', closeNow);
    };
  }, [onClose]);

  function onKey(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      if (view === 'main') onClose(true);
      else setView(view === 'newProject' ? 'move' : 'main');
      return;
    }
    if (event.target instanceof HTMLInputElement) return;
    if (event.key === 'Tab') {
      if (view !== 'newProject') onClose(false);
      return;
    }
    const items = [...(box.current?.querySelectorAll<HTMLElement>(ITEMS) ?? [])];
    const index = items.indexOf(document.activeElement as HTMLElement);
    let next = -1;
    if (event.key === 'ArrowDown') next = (index + 1) % items.length;
    else if (event.key === 'ArrowUp') next = (index - 1 + items.length) % items.length;
    else if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = items.length - 1;
    else if (event.key === 'ArrowRight' && document.activeElement?.hasAttribute('data-sub')) {
      event.preventDefault();
      setView('move');
      return;
    } else if (event.key === 'ArrowLeft' && view === 'move') {
      event.preventDefault();
      setView('main');
      return;
    }
    const target = next >= 0 ? items[next] : undefined;
    if (target) {
      event.preventDefault();
      target.focus();
    }
  }

  function item(
    key: string,
    icon: ReactNode,
    label: string,
    onClick: () => void,
    opts: { danger?: boolean; sub?: boolean; disabled?: boolean; checked?: boolean } = {},
  ) {
    return (
      <button
        key={key}
        type="button"
        role={opts.checked === undefined ? 'menuitem' : 'menuitemradio'}
        aria-checked={opts.checked === undefined ? undefined : opts.checked}
        aria-haspopup={opts.sub ? 'menu' : undefined}
        data-sub={opts.sub || undefined}
        className={`cx-ritem${opts.danger ? ' is-danger' : ''}`}
        disabled={opts.disabled}
        onClick={onClick}
      >
        {icon}
        <span>{label}</span>
        {opts.sub && <ChevronRight aria-hidden="true" className="cx-rsub" />}
        {opts.checked && <Check aria-hidden="true" className="cx-rsub" />}
      </button>
    );
  }

  const sep = (key: string) => <div key={key} role="separator" className="cx-rsep" />;

  function createProject(event: FormEvent) {
    event.preventDefault();
    const clean = name.trim();
    if (clean) onAction({ type: 'newProject', name: clean });
  }

  let body: ReactNode;
  if (view === 'move') {
    body = (
      <>
        {item('back', <ChevronLeft aria-hidden="true" />, t('chat.menu.move'), () => setView('main'))}
        {sep('s0')}
        {chat.project_id &&
          item('none', <FolderMinus aria-hidden="true" />, t('chat.move.none'), () =>
            onAction({ type: 'move', projectId: null }),
          )}
        {projects.map((p) =>
          item(
            p.id,
            <Folder aria-hidden="true" />,
            p.name,
            () => (p.id === chat.project_id ? onClose(true) : onAction({ type: 'move', projectId: p.id })),
            { checked: p.id === chat.project_id },
          ),
        )}
        {projects.length === 0 &&
          item('new', <FolderPlus aria-hidden="true" />, t('chat.menu.newProject'), () => setView('newProject'))}
      </>
    );
  } else if (view === 'newProject') {
    body = (
      <form className="cx-rform" onSubmit={createProject}>
        <label htmlFor="cx-rmenu-name">{t('chat.scope.nameLabel')}</label>
        <input
          id="cx-rmenu-name"
          value={name}
          maxLength={120}
          placeholder={t('chat.scope.namePlaceholder')}
          onChange={(e) => setName(e.target.value)}
        />
        <div className="cx-rform-actions">
          <button type="button" onClick={() => setView('move')}>
            {t('common.cancel')}
          </button>
          <button type="submit" className="cx-rsave" disabled={!name.trim()}>
            {t('chat.scope.createSave')}
          </button>
        </div>
      </form>
    );
  } else if (view === 'delete') {
    body = (
      <>
        <p id="cx-rmenu-ask" className="cx-rask">
          {t('chat.menu.deleteAsk', { title })}
        </p>
        <div className="cx-rask-actions" role="group" aria-describedby="cx-rmenu-ask">
          {item('cancel', null, t('common.cancel'), () => setView('main'))}
          {!archived && item('archive', null, t('chat.menu.archive'), () => onAction({ type: 'archive' }))}
          {item('yes', null, t('chat.menu.deleteForever'), () => onAction({ type: 'delete' }), { danger: true })}
        </div>
      </>
    );
  } else if (archived) {
    body = (
      <>
        {item('restore', <ArchiveRestore aria-hidden="true" />, t('chat.menu.restore'), () =>
          onAction({ type: 'restore' }),
        )}
        {item('export', <Download aria-hidden="true" />, t('chat.menu.export'), () => onAction({ type: 'export' }))}
        {sep('s1')}
        {item('delete', <Trash2 aria-hidden="true" />, t('chat.menu.deleteForever'), () => setView('delete'), {
          danger: true,
        })}
      </>
    );
  } else {
    body = (
      <>
        {chat.pinned
          ? item('pin', <PinOff aria-hidden="true" />, t('chat.menu.unpin'), () => onAction({ type: 'pin' }))
          : item('pin', <Pin aria-hidden="true" />, t('chat.menu.pin'), () => onAction({ type: 'pin' }))}
        {canMove &&
          item('move', <FolderInput aria-hidden="true" />, t('chat.menu.move'), () => setView('move'), {
          sub: true,
          disabled: busy,
        })}
        {item('rename', <Pencil aria-hidden="true" />, t('chat.rename'), () => onAction({ type: 'rename' }))}
        {sep('s1')}
        {item('export', <Download aria-hidden="true" />, t('chat.menu.export'), () => onAction({ type: 'export' }))}
        {chat.unread
          ? item('read', <MailOpen aria-hidden="true" />, t('chat.menu.read'), () => onAction({ type: 'read' }))
          : item('unread', <Mail aria-hidden="true" />, t('chat.menu.unread'), () => onAction({ type: 'unread' }))}
        {sep('s2')}
        {item('archive', <Archive aria-hidden="true" />, t('chat.menu.archive'), () => onAction({ type: 'archive' }))}
        {item('delete', <Trash2 aria-hidden="true" />, t('chat.menu.delete'), () => setView('delete'), {
          danger: true,
        })}
      </>
    );
  }

  return createPortal(
    <>
      <div className="cx-rmenu-backdrop" aria-hidden="true" />
      <div
        ref={box}
        className="cx-rmenu"
        role="menu"
        aria-label={t('chat.menu.label', { title })}
        onKeyDown={onKey}
      >
        {body}
      </div>
    </>,
    document.body,
  );
}
