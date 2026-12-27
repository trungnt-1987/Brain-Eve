// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// One message of the chat screen: who and when, the text (Markdown for Eve's answers) and the
// actions (copy, edit the question, save as a note, make a task of it). What Eve used is in
// the panel.
import {
  Check,
  ClipboardPlus,
  Copy,
  Ellipsis,
  ExternalLink,
  FileText,
  NotebookPen,
  Pencil,
  Square,
  Target,
  TextSelect,
  Undo2,
  User,
  Volume2,
} from 'lucide-react';
import { memo, type ReactNode, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { type ChatAttachment, type ChatMessage, type ChatReceipt, chatImageUrl, type ContextNote } from '../api';
import { MessageResonance, type MessageResonanceProps, ReactCorner } from '../features/resonance/MessageResonance';
import { PursueMessage, type PursueMessageProps, usePursue } from '../features/resonance/PursueMessage';
import { ReadAloud, useReadAloud } from '../features/voice/ReadAloud';
import { EveSymbol } from '../shell/Logo';
import { copyOrSay, useCopy } from '../ui/copy';
import { Markdown } from './Markdown';
import { MessageError, MessageFooter, MessageReroute } from './MessageFooter';
import { type PlanItem, PlanCard } from './PlanCard';
import { formatTime } from '../ui/datetime';
import { useDisplay } from '../ui/display';
import { Sheet, type SheetEntry, SheetRows } from '../ui/Sheet';
import { useLongPress } from '../ui/useLongPress';
import { usePhone } from '../ui/usePhone';
import { useGuideSource } from './useGuideSource';

export interface LiveTool {
  id: string;
  name: string;
  status: string | null;
  preview: string;
}

interface Props {
  message: ChatMessage;
  /** The chat the message is in: its pictures are read from there (5D). */
  conversationId?: string | null;
  /** The answer still being written: text so far, tools running, notes used. */
  live?: {
    tools: LiveTool[];
    compacting: boolean;
    context: ContextNote[];
    receipts?: ChatReceipt[];
    /** Guide files used so far (v0.1.0). */
    help?: { file: string; title: string; headings: string[] }[];
    /** The checklist so far (eve_plan, v0.1.0). */
    plan?: PlanItem[];
    /** ChatGPT through Codex: reconnecting, or switched to HTTPS (5C). */
    notice?: string | null;
  };
  locale: string;
  busy: boolean;
  /** Edit this question (user messages that are already stored). */
  onEdit?: (message: ChatMessage, text: string) => void;
  onSaveNote?: (message: ChatMessage) => Promise<string | null>;
  /** "Tạo việc" (round 10, G2): a card on Nhiệm vụ with a link back to this chat; gives its id. */
  onCreateTask?: (message: ChatMessage) => Promise<string | null>;
  /** Card names for the line saying another card answered (EVE-100). */
  labels?: Record<string, string>;
  /** "Hoàn tác" on a change a tool made for this answer (v0.0.3 B3). */
  onUndo?: (message: ChatMessage, index: number) => Promise<void>;
  /** An assistant's own chat: emoji, "Nên im" and "Tin này thế nào?" (v0.0.3 Q4). */
  resonance?: MessageResonanceProps;
  /** "Theo đuổi tin này" under the owner's message in an assistant's chat (bảng 2C B5). */
  pursue?: PursueMessageProps;
  /** Trợ lý chats (v0.1.4): bubbles as in Zalo, a picture beside each, the assistant's name. */
  look?: MessageLook;
  /** The last answer on the screen: a phone shows its "⋯", the others open by a long press. */
  newest?: boolean;
}

/** Who speaks in a chat drawn as bubbles: the assistant's picture and name, the owner's picture. */
export interface MessageLook {
  assistant: ReactNode;
  assistantName: string;
  owner: ReactNode;
}

/** Only an https address of Google Docs is drawn as a link: the server is not trusted blindly. */
const DOC_LINK = /^https:\/\/docs\.google\.com\/document\/d\/[A-Za-z0-9_-]{10,120}\/edit(\?usp=sharing)?$/;

/** "Mở Google Doc" and "Sao chép link" of a line that made a document (v0.1.35). */
function DocLink({ url }: { url: string }) {
  const { t } = useTranslation();
  const [copied, copy] = useCopy();
  if (!DOC_LINK.test(url)) return null;
  return (
    <>
      <a href={url} target="_blank" rel="noopener noreferrer">
        <ExternalLink aria-hidden="true" />
        {t('chat.receipts.openDoc')}
      </a>
      <button type="button" onClick={() => copy(url)}>
        {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
        {copied ? t('chat.receipts.copied') : t('chat.receipts.copyLink')}
      </button>
    </>
  );
}

/**
 * What tools changed for this answer, one line each: "Đã tạo ghi chú «…» · Hoàn tác". While the
 * answer is written the lines show without the button: the change is undone from the stored
 * answer, so the server only takes back what it recorded (v0.0.3 B3).
 */
function Receipts({
  items,
  onUndo,
}: {
  items: ChatReceipt[];
  onUndo?: (index: number) => Promise<void>;
}) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState<number | null>(null);
  if (items.length === 0) return null;
  return (
    <ul className="cx-receipts" aria-label={t('chat.receipts.title')}>
      {items.map((item, index) => (
        <li key={index} className={item.undone ? 'undone' : undefined}>
          <Check aria-hidden="true" />
          <span>{item.label}</span>
          {item.link && <DocLink url={item.link.url} />}
          {item.undone ? (
            <small>{t('chat.receipts.undone')}</small>
          ) : (
            onUndo &&
            item.undo && (
              <button
                type="button"
                disabled={busy !== null}
                onClick={() => {
                  setBusy(index);
                  void onUndo(index).finally(() => setBusy(null));
                }}
              >
                <Undo2 aria-hidden="true" />
                {busy === index ? t('chat.receipts.undoing') : t('chat.receipts.undo')}
              </button>
            )
          )}
        </li>
      ))}
    </ul>
  );
}

/**
 * Pictures of a message (5D): sent with the question or drawn by Eve. A stored one opens full
 * size from the chat; one still being sent shows this tab's copy; one drawn while the answer is
 * written shows once the answer is stored.
 */
function Pictures({
  items,
  conversationId,
  stored,
  label,
}: {
  items: ChatAttachment[];
  conversationId?: string | null;
  stored: boolean;
  label: string;
}) {
  const { t } = useTranslation();
  /** Pictures the server no longer has: cleaned after 30 days or past the size cap (D1). */
  const [gone, setGone] = useState<string[]>([]);
  if (items.length === 0) return null;
  return (
    <ul className="cx-pictures" aria-label={label}>
      {items.map((item) => {
        const url = stored && conversationId ? chatImageUrl(conversationId, item.id) : null;
        const src = item.preview ?? url;
        const ratio = item.width && item.height ? `${item.width} / ${item.height}` : undefined;
        const lost = () => setGone((ids) => (ids.includes(item.id) ? ids : [...ids, item.id]));
        return (
          <li key={item.id}>
            {gone.includes(item.id) ? (
              <span className="cx-picture-wait" style={{ aspectRatio: ratio }}>
                {t('chat.pictures.cleaned')}
              </span>
            ) : src ? (
              url ? (
                <a href={url} target="_blank" rel="noopener noreferrer" title={t('chat.pictures.open')}>
                  <img src={src} alt={item.name} loading="lazy" style={{ aspectRatio: ratio }} onError={lost} />
                </a>
              ) : (
                <img src={src} alt={item.name} style={{ aspectRatio: ratio }} />
              )
            ) : (
              <span className="cx-picture-wait" style={{ aspectRatio: ratio }} role="status">
                {t('chat.pictures.saving')}
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/**
 * While Eve searches or thinks (a tool is open), only three soft dots show: what Eve is doing is
 * not written out (v0.1.13). An answer without a word yet shows its own three dots. Notes and tools used are listed in the right panel (About this chat).
 */
function RunningTools({ tools }: { tools: LiveTool[] }) {
  const { t } = useTranslation();
  if (!tools.some((tool) => tool.status === null)) return null;
  return (
    <p className="cx-typing" role="status" aria-label={t('chat.writing')}>
      <span />
      <span />
      <span />
    </p>
  );
}

/** A long chat is hundreds of these: a key typed in the question box draws none of them again. */
export const MessageView = memo(function MessageView({
  message,
  conversationId,
  live,
  busy,
  onEdit,
  onSaveNote,
  onCreateTask,
  labels,
  onUndo,
  resonance,
  pursue,
  look,
  newest = false,
}: Props) {
  const { t } = useTranslation();
  const phone = usePhone();
  useDisplay(); // the clock of Settings > Hiển thị
  const [guideOn] = useGuideSource();
  const [copied, setCopied] = useState(false);
  const [saved, setSaved] = useState<string | null>(null);
  const [task, setTask] = useState<string | null>(null);
  const [making, setMaking] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const box = useRef<HTMLTextAreaElement | null>(null);
  const mine = message.role === 'user';
  const time = formatTime(message.created_at);

  useEffect(() => {
    if (editing !== null) box.current?.focus();
  }, [editing]);

  async function copy() {
    if (await copyOrSay(message.content)) {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    }
  }

  async function save() {
    if (!onSaveNote) return;
    setSaved(await onSaveNote(message));
  }

  function makeTask() {
    if (!onCreateTask) return;
    setMaking(true);
    void onCreateTask(message)
      .then(setTask)
      .finally(() => setMaking(false));
  }

  const flags = (
    <>
      {mine && message.meta?.steered && <span className="muted"> · {t('chat.steered')}</span>}
      {mine && message.meta?.chat_plan && <span className="muted"> · {t('chat.goal.planTag')}</span>}
      {mine && message.meta?.chat_goal && (
        <span className="muted">
          {' · '}
          {t(message.meta.chat_goal.auto ? 'chat.goal.autoTag' : 'chat.goal.tag', {
            n: message.meta.chat_goal.round,
            max: 5,
          })}
        </span>
      )}
    </>
  );
  const stamp = (
    <time dateTime={message.created_at} title={!mine && message.model ? message.model : undefined}>
      {time}
    </time>
  );
  const body = (
    <>
      <MessageReroute message={message} labels={labels} />
      {live && message.content && <RunningTools tools={live.tools} />}
      {live?.compacting && <p className="muted">{t('chat.compacting')}</p>}
      {live?.notice && (
        <p className="muted" role="status">
          {t(`chat.notice.${live.notice}`, { defaultValue: '' })}
        </p>
      )}

      {editing !== null ? (
        <form
          className="cx-edit"
          onSubmit={(e) => {
            e.preventDefault();
            if (editing.trim()) onEdit?.(message, editing.trim());
            setEditing(null);
          }}
        >
          <label className="visually-hidden" htmlFor={`edit-${message.id}`}>
            {t('chat.editLabel')}
          </label>
          <textarea
            id={`edit-${message.id}`}
            ref={box}
            value={editing}
            maxLength={32000}
            rows={Math.min(8, editing.split('\n').length + 1)}
            onChange={(e) => setEditing(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') setEditing(null);
            }}
          />
          <p className="muted">{t('chat.editNote')}</p>
          <div className="cx-edit-actions">
            <button type="button" className="cx-ghost" onClick={() => setEditing(null)}>
              {t('common.cancel')}
            </button>
            <button type="submit" className="cx-primary" disabled={!editing.trim() || busy}>
              {t('chat.resend')}
            </button>
          </div>
        </form>
      ) : mine ? (
        <>
          <p className="cx-user-text">{message.content}</p>
          <Pictures
            items={(message.meta?.attachments ?? []).filter((f) => f.kind === 'image')}
            conversationId={conversationId}
            stored={message.id > 0}
            label={t('chat.pictures.sent')}
          />
          {(message.meta?.attachments ?? []).some((f) => f.kind !== 'image') && (
            <ul className="cx-files cx-files-sent" aria-label={t('chat.files.sent')}>
              {message.meta?.attachments?.filter((f) => f.kind !== 'image').map((f) => (
                <li key={f.id} className="cx-file">
                  <FileText aria-hidden="true" />
                  <span className="cx-file-name">{f.name}</span>
                </li>
              ))}
            </ul>
          )}
        </>
      ) : message.content ? (
        <Markdown text={message.content} />
      ) : live ? (
        <p className="cx-typing" role="status" aria-label={t('chat.writing')}>
          <span />
          <span />
          <span />
        </p>
      ) : null}

      {!mine && (
        <Pictures
          items={message.meta?.images ?? []}
          conversationId={conversationId}
          stored={!live && message.id > 0}
          label={t('chat.pictures.drawn')}
        />
      )}
      {!mine && !live && guideOn && (message.meta?.help ?? []).length > 0 && (
        <p className="cx-guide-source muted">
          {t('chat.guideSource', {
            titles: (message.meta?.help ?? []).map((g) => g.title).join(', '),
          })}
        </p>
      )}
      {!mine && !live && <PlanCard items={message.meta?.plan ?? []} />}
      {!mine && !live && (
        <Receipts
          items={message.meta?.receipts ?? []}
          onUndo={onUndo && message.id > 0 ? (index) => onUndo(message, index) : undefined}
        />
      )}
      {!mine && !live && message.meta?.memory_claim && (
        <p className="cx-memory-claim" role="note">
          {t('chat.memoryClaim')}
        </p>
      )}
      {!mine && !live && (
        <>
          <MessageError message={message} />
          <MessageFooter message={message} />
        </>
      )}
    </>
  );
  const canAct = !live && editing === null && message.id > 0;
  const actions = canAct && (
    <div className="cx-actions">
      <button type="button" onClick={() => void copy()} aria-label={t('chat.copyMessage')} title={t('chat.copy')}>
        {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
        <span>{copied ? t('chat.copied') : t('chat.copy')}</span>
      </button>
      {!mine && message.content && <ReadAloud id={`msg-${message.id}`} text={message.content} />}
      {mine && onEdit && (
        <button
          type="button"
          onClick={() => setEditing(message.content)}
          disabled={busy}
          aria-label={t('chat.edit')}
          title={t('chat.edit')}
        >
          <Pencil aria-hidden="true" />
          <span>{t('chat.edit')}</span>
        </button>
      )}
      {!mine && message.content && onSaveNote && (
        <button
          type="button"
          onClick={() => void save()}
          disabled={saved !== null}
          aria-label={saved ? t('chat.savedNote') : t('chat.saveNote')}
          title={saved ? t('chat.savedNote') : t('chat.saveNote')}
        >
          <NotebookPen aria-hidden="true" />
          <span>{saved ? t('chat.savedNote') : t('chat.saveNote')}</span>
        </button>
      )}
      {message.content && onCreateTask && (
        <button
          type="button"
          onClick={makeTask}
          disabled={task !== null || making}
          aria-label={task ? t('chat.taskMade') : t('chat.makeTask')}
          title={task ? t('chat.taskMade') : t('chat.makeTask')}
        >
          <ClipboardPlus aria-hidden="true" />
          <span>{task ? t('chat.taskMade') : t('chat.makeTask')}</span>
        </button>
      )}
      {look && mine && pursue && <PursueMessage {...pursue} compact />}
    </div>
  );
  const notes = (
    <>
      {saved && (
        <p className="cx-saved" role="status">
          {t('chat.savedAs')} <Link to={`/brain?note=${encodeURIComponent(saved)}`}>{saved}</Link>
        </p>
      )}
      {task && (
        <p className="cx-saved" role="status">
          {t('chat.taskMadeLong')} <Link to={`/tasks?card=${encodeURIComponent(task)}`}>{t('chat.openTask')}</Link>
        </p>
      )}
    </>
  );
  const rated = Boolean(resonance) && !mine && !live && message.id > 0 && message.status === 'complete';
  const cls = `cx-msg cx-msg-${message.role} cx-msg-${message.status}${live ? ' cx-msg-live' : ''}`;
  const anchor = message.id > 0 ? `msg-${message.id}` : undefined;

  if (phone) {
    const who = mine ? t('chat.you') : (look?.assistantName ?? 'Eve');
    return (
      <PhoneMessage
        id={anchor}
        className={cls}
        live={Boolean(live)}
        message={message}
        who={who}
        sub={[who, time, mine ? null : message.model].filter(Boolean).join(' · ')}
        meta={
          mine && (message.meta?.steered || message.meta?.chat_plan || message.meta?.chat_goal) ? (
            <p className="cx-ph-meta">
              {stamp}
              {flags}
            </p>
          ) : null
        }
        visible={newest}
        copied={copied}
        resonance={rated ? resonance : undefined}
        pursue={mine ? pursue : undefined}
        notes={notes}
        items={
          canAct
            ? [
                { icon: Copy, label: t('chat.copy'), onSelect: () => void copy() },
                ...(mine && onEdit
                  ? [{ icon: Pencil, label: t('chat.edit'), disabled: busy, onSelect: () => setEditing(message.content) }]
                  : []),
                ...(!mine && message.content && onSaveNote
                  ? [
                      {
                        icon: NotebookPen,
                        label: saved ? t('chat.savedNote') : t('chat.saveNote'),
                        disabled: saved !== null,
                        onSelect: () => void save(),
                      },
                    ]
                  : []),
                ...(message.content && onCreateTask
                  ? [
                      {
                        icon: ClipboardPlus,
                        label: task ? t('chat.taskMade') : t('chat.makeTask'),
                        disabled: task !== null || making,
                        onSelect: () => makeTask(),
                      },
                    ]
                  : []),
              ]
            : null
        }
      >
        {body}
      </PhoneMessage>
    );
  }

  if (look) {
    return (
      <article
        id={anchor}
        className={`${cls} cx-zalo${rated ? ' has-react' : ''}`}
        aria-busy={live ? 'true' : undefined}
      >
        <div className="cx-avatar" aria-hidden="true">
          {mine ? look.owner : look.assistant}
        </div>
        <div className="cx-zcol">
          {!mine && <b className="cx-zname">{look.assistantName}</b>}
          <div className="cx-zrow">
            <div className="cx-bubble">
              {body}
              <p className="cx-zmeta">
                {stamp}
                {flags}
              </p>
              {rated && resonance && <ReactCorner {...resonance} />}
            </div>
            {actions}
          </div>
          {rated && resonance && (resonance.reaction?.auto || resonance.report) && (
            <MessageResonance {...resonance} extras />
          )}
          {notes}
        </div>
      </article>
    );
  }

  return (
    <article id={anchor} className={cls} aria-busy={live ? 'true' : undefined}>
      <div className="cx-avatar" aria-hidden="true">
        {mine ? <User /> : <EveSymbol size={28} />}
      </div>
      <div className="cx-msg-body">
        <header>
          <b>{mine ? t('chat.you') : 'Eve'}</b>
          {/* The model is named on hover only, as in ma_nguon-mau (review C3, 26/11). */}
          {stamp}
          {flags}
        </header>
        {body}
        {rated && resonance && <MessageResonance {...resonance} />}
        {actions}
        {mine && pursue && !live && editing === null && message.id > 0 && <PursueMessage {...pursue} />}
        {notes}
      </div>
    </article>
  );
});

/**
 * One message on a phone: the owner's words in a bubble at the right, an answer over the whole
 * width. What can be done with it opens by a long press (or "⋯" under the newest answer), so
 * no row of buttons stands under every message.
 */
function PhoneMessage({
  id,
  className,
  live,
  message,
  who,
  sub,
  meta,
  visible,
  copied,
  resonance,
  pursue,
  notes,
  items,
  children,
}: {
  id?: string;
  className: string;
  live: boolean;
  message: ChatMessage;
  who: string;
  /** Who, when and which model: the heading of the sheet. */
  sub: string;
  meta: ReactNode;
  visible: boolean;
  copied: boolean;
  resonance?: MessageResonanceProps;
  pursue?: PursueMessageProps;
  notes: ReactNode;
  /** Null while nothing can be done with the message (being written or edited). */
  items: SheetEntry[] | null;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const [sheet, setSheet] = useState<'actions' | 'text' | null>(null);
  const press = useLongPress();
  const reading = useReadAloud(`msg-${message.id}`, message.content);
  const goal = usePursue(pursue);
  const mine = message.role === 'user';
  const emoji = resonance?.reaction?.emoji ?? null;

  const rows: SheetEntry[] = [...(items ?? [])];
  if (message.content) {
    rows.splice(1, 0, { icon: TextSelect, label: t('chat.phone.select'), stay: true, onSelect: () => setSheet('text') });
    if (!mine)
      rows.splice(2, 0, {
        icon: reading.speaking ? Square : Volume2,
        label: reading.speaking ? t('voice.read.stop') : t('voice.read.start'),
        onSelect: reading.toggle,
      });
  }
  if (pursue)
    rows.push({
      icon: Target,
      label: goal.label,
      sub: goal.done ? undefined : t('resonance.pursue.help'),
      disabled: goal.busy || goal.done,
      onSelect: goal.run,
    });

  return (
    <article id={id} className={`${className} cx-ph-msg`} aria-busy={live ? 'true' : undefined} aria-label={who}>
      <div className="cx-ph-bubble" {...(items ? press(() => setSheet('actions')) : {})}>
        {children}
        {meta}
        {emoji && (
          <span className="cx-ph-emoji" role="img" aria-label={t('resonance.msg.reactWith', { emoji })}>
            {emoji}
          </span>
        )}
      </div>
      {items && (
        <button
          type="button"
          className={visible ? 'pb-ib quiet cx-ph-more' : 'cx-ph-more hidden-until-focus'}
          aria-haspopup="dialog"
          aria-label={t('chat.phone.actions')}
          onClick={() => setSheet('actions')}
        >
          <Ellipsis aria-hidden="true" />
        </button>
      )}
      {reading.speaking && (
        <button type="button" className="ph-chip on cx-ph-stop" onClick={reading.toggle}>
          <Square aria-hidden="true" />
          {t('voice.read.stop')}
        </button>
      )}
      {resonance && (resonance.reaction?.auto || resonance.report) && <MessageResonance {...resonance} extras />}
      {copied && (
        <p className="cx-saved" role="status">
          {t('chat.copied')}
        </p>
      )}
      {notes}
      {goal.made && (
        <p className="cx-saved" role="status">
          {t('resonance.pursue.done', { title: goal.made.title })}
        </p>
      )}
      {(goal.error ?? reading.error) && (
        <p className="error" role="alert">
          {goal.error ?? reading.error}
        </p>
      )}
      {sheet === 'actions' && (
        <Sheet title={sub} onClose={() => setSheet(null)}>
          {resonance && (
            <div className="cx-ph-react" role="group" aria-label={t('resonance.msg.react')}>
              {resonance.choices.map((choice) => {
                const on = emoji === choice;
                return (
                  <button
                    key={choice}
                    type="button"
                    aria-pressed={on}
                    aria-label={t(on ? 'resonance.msg.takeBack' : 'resonance.msg.reactWith', { emoji: choice })}
                    onClick={() => {
                      setSheet(null);
                      resonance.onReact(on ? null : choice);
                    }}
                  >
                    {choice}
                  </button>
                );
              })}
            </div>
          )}
          <SheetRows items={rows} onClose={() => setSheet(null)} />
        </Sheet>
      )}
      {sheet === 'text' && (
        <Sheet title={t('chat.phone.selectTitle')} tall onClose={() => setSheet(null)}>
          <div className="sheet-text cx-ph-text">{mine ? <p className="cx-user-text">{message.content}</p> : <Markdown text={message.content} />}</div>
        </Sheet>
      )}
    </article>
  );
}
