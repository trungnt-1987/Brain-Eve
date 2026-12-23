// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The "+" button at the left of the chat box (M12, owner 02/12: "như mã nguồn mẫu"): one menu
// with what can be added to a message. The rows follow the order of ma_nguon-mau's menu; what
// Eve can already do works, the rest is greyed with "Sắp có" and one line on what it will do,
// as Settings shows sections that are not built yet (M9.2 G5).
//
// Working today: "Đính kèm file" (v0.0.3: PDF, Word, Excel, TXT, MD, CSV read as text; pictures
// from Đợt 5, 5D), "Tạo ảnh" (5D: Eve's own row, not in ma_nguon-mau's menu), "Chọn ghi chú trong bộ não" (the same attachment as "Hỏi Eve về ghi chú này" in
// the Second Brain, so only for a new chat) and "Kết nối" (opens the Kết nối screen).
import {
  Bot,
  BookOpen,
  FileText,
  FolderOpen,
  GitBranch,
  ImagePlus,
  type LucideIcon,
  ListChecks,
  Paperclip,
  Plug,
  Plus,
  Search,
  SquareSlash,
  Undo2,
  Lightbulb,
  X,
} from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';

import { request } from '../api';
import { listNotes, type NoteSummary, searchNotes } from '../brainApi';
import { useDialogKeys } from '../features/learning/dialog';
import { ActionSheet } from '../ui/Sheet';
import { usePhone } from '../ui/usePhone';

type ItemId =
  | 'attach'
  | 'draw'
  | 'folder'
  | 'github'
  | 'undo'
  | 'note'
  | 'commands'
  | 'connect'
  | 'assistant'
  | 'suggest'
  | 'plan';

interface Item {
  id: ItemId;
  icon: LucideIcon;
  /** Built in this version; the others show "Sắp có". */
  ready?: boolean;
  /** Key shown on the right, as in the sample ("Ctrl+U", "/"). */
  keys?: string;
}

/** Same order as the sample's menu. */
export const PLUS_ITEMS: readonly Item[] = [
  { id: 'attach', icon: Paperclip, keys: 'Ctrl+U', ready: true },
  { id: 'draw', icon: ImagePlus, ready: true },
  { id: 'folder', icon: FolderOpen },
  { id: 'github', icon: GitBranch },
  { id: 'undo', icon: Undo2 },
  { id: 'note', icon: BookOpen, ready: true },
  { id: 'commands', icon: SquareSlash, keys: '/', ready: true },
  { id: 'connect', icon: Plug, ready: true },
  { id: 'assistant', icon: Bot, ready: true },
  { id: 'suggest', icon: Lightbulb, ready: true },
  { id: 'plan', icon: ListChecks, ready: true },
];

interface Props {
  /** A chat is open: a note can only go with the first message of a new chat. */
  started: boolean;
  disabled: boolean;
  onAttachNote: (note: { path: string; title: string }) => void;
  /** Files picked with "Đính kèm file" or Ctrl+U. */
  onAttachFiles: (files: File[]) => void;
  /** "Lệnh và kỹ năng": put "/" in the box, which opens the "/" menu (v0.0.3 A8). */
  onSlash?: () => void;
  /** "Tạo ảnh": opens the drawing box (5D); without it the row is not shown. */
  onDraw?: () => void;
  /** "Gợi ý câu tiếp theo" switch of this browser (v0.1.0); without it the row stays off. */
  suggestOn?: boolean;
  onSuggest?: (on: boolean) => void;
  /** "Ghim thư mục làm việc" and "Hoàn tác thay đổi của Eve" (v0.1.0); without them the rows
   * stay "Sắp có". The undo row needs an open chat. */
  onFolder?: () => void;
  onChanges?: () => void;
  onRepo?: () => void;
}

/** What "Đính kèm file" accepts: the types the server can read as text (as Dự án) and pictures
 * the Models can look at (5D). */
export const IMAGE_TYPES = '.jpg,.jpeg,.png,.webp,.gif';
export const ATTACH_TYPES = `.pdf,.docx,.xlsx,.txt,.md,.csv,${IMAGE_TYPES}`;

/** A picture by its name, as the server decides (eve.media.image_prep.is_image_name). */
export function isImageName(name: string): boolean {
  const dot = name.lastIndexOf('.');
  return dot >= 0 && IMAGE_TYPES.split(',').includes(name.slice(dot).toLowerCase());
}

export function ComposerPlus({
  started,
  disabled,
  onAttachNote,
  onAttachFiles,
  onSlash,
  onDraw,
  suggestOn,
  onSuggest,
  onFolder,
  onChanges,
  onRepo,
}: Props) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const phone = usePhone();
  const [open, setOpen] = useState(false);
  const [picker, setPicker] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const menuId = useId();
  const fileInput = useRef<HTMLInputElement>(null);
  /** "Kế hoạch việc dài": whether the Model may keep a checklist; read when the menu opens. */
  const [planOn, setPlanOn] = useState<boolean | null>(null);

  // Ctrl+U (Cmd+U) opens the file picker, as in ma_nguon-mau.
  useEffect(() => {
    if (disabled) return;
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey && event.key.toLowerCase() === 'u') {
        event.preventDefault();
        fileInput.current?.click();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [disabled]);

  // The menu: focus on the first row; arrows, Home and End move; Esc or a click outside closes.
  // On a phone it is a sheet, which looks after its own focus.
  useEffect(() => {
    if (!open || phone) return;
    const rows = () => Array.from(box.current?.querySelectorAll<HTMLElement>('[role^="menuitem"]') ?? []);
    rows()[0]?.focus();
    const onDown = (event: PointerEvent) => {
      if (box.current && !box.current.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (!box.current?.contains(document.activeElement)) return;
      const list = rows();
      const at = list.indexOf(document.activeElement as HTMLElement);
      if (event.key === 'Escape') {
        event.preventDefault();
        setOpen(false);
        button.current?.focus();
      } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault();
        const step = event.key === 'ArrowDown' ? 1 : -1;
        list[(at + step + list.length) % list.length]?.focus();
      } else if (event.key === 'Home' || event.key === 'End') {
        event.preventDefault();
        list[event.key === 'Home' ? 0 : list.length - 1]?.focus();
      } else if (event.key === 'Tab') {
        setOpen(false);
      }
    };
    document.addEventListener('pointerdown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('pointerdown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open, phone]);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    request<{ enabled: boolean }>('GET', '/api/chat/plan', undefined, { background: true }).then(
      (answer) => alive && setPlanOn(answer.enabled),
      () => undefined,
    );
    return () => {
      alive = false;
    };
  }, [open]);

  function togglePlan() {
    const next = !(planOn ?? true);
    setPlanOn(next);
    request<{ enabled: boolean }>('PUT', '/api/chat/plan', { enabled: next }).then(
      (answer) => setPlanOn(answer.enabled),
      () => setPlanOn(!next),
    );
  }

  function choose(id: ItemId) {
    // The two switches stay open so the new state is seen.
    if (id !== 'suggest' && id !== 'plan') setOpen(false);
    if (id === 'attach') fileInput.current?.click();
    else if (id === 'note') setPicker(true);
    else if (id === 'connect') void navigate('/connections');
    else if (id === 'commands') onSlash?.();
    else if (id === 'assistant') void navigate('/partners');
    else if (id === 'draw') onDraw?.();
    else if (id === 'suggest') onSuggest?.(!suggestOn);
    else if (id === 'plan') togglePlan();
    else if (id === 'folder') onFolder?.();
    else if (id === 'undo') onChanges?.();
    else if (id === 'github') onRepo?.();
  }

  /** What each row can do now. */
  const items = PLUS_ITEMS.filter(({ id }) => id !== 'draw' || onDraw).map((item) => {
    const { id, ready } = item;
    const here = ready || (id === 'folder' && Boolean(onFolder)) || (id === 'undo' && Boolean(onChanges)) || (id === 'github' && Boolean(onRepo));
    const blocked = (id === 'note' && started) || (id === 'undo' && here && !started);
    const off = !here || blocked || (id === 'suggest' && !onSuggest);
    const state = id === 'suggest' ? suggestOn : id === 'plan' ? (planOn ?? true) : undefined;
    return { ...item, here, blocked, off, state };
  });

  return (
    <div className="cx-plus" ref={box}>
      <input
        ref={fileInput}
        type="file"
        multiple
        hidden
        accept={ATTACH_TYPES}
        data-testid="attach-input"
        onChange={(event) => {
          const picked = Array.from(event.target.files ?? []);
          event.target.value = '';
          if (picked.length) onAttachFiles(picked);
        }}
      />
      <button
        type="button"
        ref={button}
        className="cx-icon cx-plus-btn"
        aria-haspopup={phone ? 'dialog' : 'menu'}
        aria-expanded={open}
        aria-controls={open && !phone ? menuId : undefined}
        aria-label={t('chat.plus.open')}
        title={t('chat.plus.open')}
        disabled={disabled}
        onClick={() => setOpen((value) => !value)}
      >
        <Plus aria-hidden="true" />
      </button>
      {open && phone && (
        <ActionSheet
          title={t('chat.plus.menu')}
          onClose={() => setOpen(false)}
          items={items
            // What cannot be used in this chat is left out: a phone has no room for it.
            .filter((item) => !item.off)
            .map((item) => ({
              id: item.id,
              icon: item.icon,
              label: t(`chat.plus.items.${item.id}`),
              checked: item.state,
              stay: item.state !== undefined,
              onSelect: () => choose(item.id),
            }))}
        />
      )}
      {open && !phone && (
        <div className="cx-plus-menu" id={menuId} role="menu" aria-label={t('chat.plus.menu')}>
          {items.map(({ id, icon: Icon, here, blocked, off, state, keys }) => {
            return (
              <button
                key={id}
                type="button"
                role={state === undefined ? 'menuitem' : 'menuitemcheckbox'}
                aria-checked={state}
                className={off ? 'cx-plus-item off' : 'cx-plus-item'}
                aria-disabled={off || undefined}
                title={blocked ? t(id === 'undo' ? 'chat.plus.undoOpenOnly' : 'chat.plus.noteNewOnly') : !here ? t(`chat.plus.soon.${id}`) : undefined}
                onClick={() => {
                  if (!off) choose(id);
                }}
              >
                <Icon aria-hidden="true" />
                <span className="cx-plus-text">
                  <span>{t(`chat.plus.items.${id}`)}</span>
                  {!here && <small>{t(`chat.plus.soon.${id}`)}</small>}
                  {blocked && <small>{t(id === 'undo' ? 'chat.plus.undoOpenOnly' : 'chat.plus.noteNewOnly')}</small>}
                  {here && !blocked && (id === 'suggest' || id === 'plan' || id === 'folder' || id === 'undo' || id === 'github') && (
                    <small>{t(`chat.plus.hint.${id}`)}</small>
                  )}
                </span>
                {!here ? (
                  <span className="nav-soon">{t('shell.soon')}</span>
                ) : state !== undefined ? (
                  <span className={state ? 'cx-plus-state on' : 'cx-plus-state'}>
                    {t(state ? 'chat.plus.state.on' : 'chat.plus.state.off')}
                  </span>
                ) : (
                  keys && (
                    <kbd className="cx-plus-kbd" aria-hidden="true">
                      {keys}
                    </kbd>
                  )
                )}
              </button>
            );
          })}
        </div>
      )}
      {picker && (
        <NotePicker
          onClose={() => setPicker(false)}
          onPick={(note) => {
            setPicker(false);
            onAttachNote(note);
          }}
        />
      )}
    </div>
  );
}

/** Find a note of this Brain by its title or words, and attach it. */
export function NotePicker({
  onClose,
  onPick,
}: {
  onClose: () => void;
  onPick: (note: { path: string; title: string }) => void;
}) {
  const { t } = useTranslation();
  const titleId = useId();
  const dialog = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState('');
  const [all, setAll] = useState<NoteSummary[] | null>(null);
  /** Server hits, with the words they answer (older answers are ignored). */
  const [hits, setHits] = useState<{ words: string; rows: { path: string; title: string }[] } | null>(null);
  const [failed, setFailed] = useState(false);
  useDialogKeys(dialog, input, onClose);

  useEffect(() => {
    let live = true;
    listNotes()
      .then((notes) => live && setAll(notes))
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, []);

  // Words inside the notes are searched on the server, after a short pause in typing.
  useEffect(() => {
    const words = query.trim();
    if (words.length < 2) return;
    let live = true;
    const timer = window.setTimeout(() => {
      searchNotes(words)
        .then((found) => live && setHits({ words, rows: found.map((h) => ({ path: h.path, title: h.title || h.path })) }))
        .catch(() => live && setHits({ words, rows: [] }));
    }, 250);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [query]);

  const lower = query.trim().toLocaleLowerCase();
  const byTitle = (all ?? [])
    .filter((n) => !lower || `${n.title} ${n.path}`.toLocaleLowerCase().includes(lower))
    .slice(0, 50)
    .map((n) => ({ path: n.path, title: n.title || n.path }));
  const seen = new Set(byTitle.map((n) => n.path));
  const found = hits && hits.words === query.trim() ? hits.rows : [];
  const rows = [...byTitle, ...found.filter((h) => !seen.has(h.path))].slice(0, 60);

  return createPortal(
    <div className="key-scrim pw-scrim" onPointerDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="key-dialog cx-note-dialog" role="dialog" aria-modal="true" aria-labelledby={titleId} ref={dialog} tabIndex={-1}>
        <div className="key-dialog-head">
          <h2 id={titleId}>
            <BookOpen aria-hidden="true" />
            {t('chat.plus.pickTitle')}
          </h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label={t('chat.plus.close')}>
            <X aria-hidden="true" />
          </button>
        </div>
        <div className="key-dialog-body cx-note-body">
          <label className="cx-note-search">
            <Search aria-hidden="true" />
            <span className="visually-hidden">{t('chat.plus.pickSearch')}</span>
            <input
              ref={input}
              type="search"
              value={query}
              maxLength={200}
              placeholder={t('chat.plus.pickSearch')}
              onChange={(e) => setQuery(e.target.value)}
            />
          </label>
          {failed && (
            <p className="error" role="alert">
              {t('chat.plus.pickFailed')}
            </p>
          )}
          {!failed && all === null && (
            <p className="muted" role="status">
              {t('common.loading')}
            </p>
          )}
          {all !== null && rows.length === 0 && <p className="muted">{t('chat.plus.pickNone')}</p>}
          {rows.length > 0 && (
            <ul className="cx-note-list">
              {rows.map((note) => (
                <li key={note.path}>
                  <button type="button" onClick={() => onPick(note)}>
                    <FileText aria-hidden="true" />
                    <span>
                      <b>{note.title}</b>
                      {note.title !== note.path && <small>{note.path}</small>}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
