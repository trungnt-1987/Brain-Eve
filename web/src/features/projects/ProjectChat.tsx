// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The middle of a project page: the project's chats, and one chat with sources under each
// answer and "Eve đã ghi nhớ: …" with Undo when Eve saves a project memory (round 5, Y3).
import { confirm } from '../../ui/confirm';
import { ArrowLeft, ArrowUp, Cpu, FileText, FolderInput, LogOut, MessageCircle, MessageSquarePlus, NotebookText, Square, Undo2 } from 'lucide-react';
import {
  type FormEvent,
  type KeyboardEvent,
  useCallback,
  useEffect,
  useLayoutEffect,
  useReducer,
  useRef,
  useState,
} from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { type ChatMessage, type Conversation, currentCsrfToken, listMessages, listProviders, type ProviderInfo } from '../../api';
import { ModelSheet } from '../../chat/ModelSheet';
import { BarButton, PhoneHead } from '../../shell/phone/PhoneBar';
import { PhoneItem } from '../../ui/phoneKit';
import { Sheet } from '../../ui/Sheet';
import { useKept, useKeptNote } from '../../ui/useKept';
import { ComposerTools, type ComposerToolsProps, contextTokens, type Effort, isEffort } from '../../chat/ComposerTools';
import '../../chat/chat.css';
import { Markdown } from '../../chat/Markdown';
import { errorReason, errorText, MessageError, MessageFooter } from '../../chat/MessageFooter';
import { type Asked, useAsked } from '../../chat/lost';
import { ChatSocket, type ConnectionState, type ServerEvent } from '../../chat/socket';
import {
  chatsOutsideProjects,
  deleteMemory,
  moveChat,
  type Project,
  projectChats,
  type SavedMemory,
  type SourceRef,
} from './api';
import { useDialogKeys } from '../learning/dialog';
import { formatWhen, projectError } from './common';

interface ToolActivity {
  id: string;
  name: string;
  status: string | null;
  preview: string;
}

interface Pending {
  text: string;
  compacting: boolean;
  tools: ToolActivity[];
  sources: SourceRef[];
  memories: SavedMemory[];
  /** The connection it came over is gone; the server is asked what became of it. */
  lost?: boolean;
}

type ConfirmEvent = Extract<ServerEvent, { type: 'tool_confirm' }>;

/** A negative id for a question shown before the server numbers it. */
function localId(): number {
  return -Date.now();
}

const EMPTY_PENDING: Pending = { text: '', compacting: false, tools: [], sources: [], memories: [] };

export function ProjectChat({
  project,
  activeId,
  onOpen,
  onChanged,
  phone = false,
}: {
  project: Project;
  activeId: string | null;
  onOpen: (conversationId: string | null) => void;
  onChanged: () => void;
  /** A phone: the open chat takes the whole screen, with a bar of its own. */
  phone?: boolean;
}) {
  const { t, i18n } = useTranslation();
  const [chats, setChats] = useState<Conversation[]>([]);
  // Messages are kept with the chat they belong to, so switching chats never shows old rows.
  const [loaded, setLoaded] = useState<{ id: string | null; rows: ChatMessage[] }>({ id: null, rows: [] });
  const messages = loaded.id === activeId ? loaded.rows : [];
  const [draft, setDraft] = useKept(`project.${project.id}.chat`, '');
  const [pending, setPending] = useState<Pending | null>(null);
  const [connection, setConnection] = useState<ConnectionState>('connecting');
  const [error, setError] = useKeptNote<string | null>(`project.${project.id}.chat.error`, null);
  const [confirming, setConfirming] = useState<ConfirmEvent | null>(null);
  const [undone, setUndone] = useState<Set<string>>(new Set());
  const [picking, setPicking] = useState<Conversation[] | null>(null);
  // The card, model and Effort of the open chat only, as in the main chat box (v0.1.16 #13):
  // null = nothing picked, the chat keeps its own card (a new chat: the project's).
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [defaultProvider, setDefaultProvider] = useState('');
  const [modelOpen, setModelOpen] = useState(false);
  const [picked, setPicked] = useState<{ chat: string | null; provider: string; model: string } | null>(null);
  const [effortPick, setEffortPick] = useState<{ chat: string | null; level: Effort | null } | null>(null);
  const socket = useRef<ChatSocket | null>(null);
  /** The question whose answer is awaited (RQA1-04). */
  const asked = useAsked();
  /** Questions that never reached Eve while another chat was on screen: each goes back in the box
   * when its own chat is open again (R3S-02). */
  const unsent = useRef<Asked[]>([]);
  /** The project's chats have come at least once. */
  const listed = useRef(false);
  const activeRef = useRef<string | null>(activeId);
  const onOpenRef = useRef(onOpen);
  const bottom = useRef<HTMLDivElement | null>(null);
  const input = useRef<HTMLTextAreaElement | null>(null);

  // One line, as tall as "Gửi" (owner, M12 03/12); it grows with the text up to about six
  // lines, then scrolls.
  useLayoutEffect(() => {
    const box = input.current;
    if (!box) return;
    box.style.height = 'auto';
    box.style.height = `${Math.min(box.scrollHeight, 160)}px`;
  }, [draft]);

  useEffect(() => {
    activeRef.current = activeId;
    onOpenRef.current = onOpen;
  }, [activeId, onOpen]);

  useEffect(() => {
    let live = true;
    listProviders()
      .then((list) => {
        if (!live) return;
        setProviders(list.providers);
        setDefaultProvider(list.default);
      })
      .catch(() => undefined); // no picker without the cards; the chat still works
    return () => {
      live = false;
    };
  }, []);

  const [chatsVersion, refreshChats] = useReducer((n: number) => n + 1, 0);

  useEffect(() => {
    let active = true;
    projectChats(project.id)
      .then((rows) => {
        if (!active) return;
        setChats(rows);
        listed.current = true;
      })
      .catch(() => undefined); // keep the old list
    return () => {
      active = false;
    };
  }, [project.id, chatsVersion]);

  const showMessages = useCallback((id: string) => {
    void listMessages(id).then((rows) => {
      if (activeRef.current === id) setLoaded({ id, rows });
    });
  }, []);

  useEffect(() => {
    if (!activeId) return undefined;
    let active = true;
    listMessages(activeId)
      .then((rows) => {
        if (active) setLoaded({ id: activeId, rows });
      })
      .catch((err: unknown) => {
        if (active) setError(projectError(err, t));
      });
    return () => {
      active = false;
    };
  }, [activeId, t, setError]);

  const handleEvent = useCallback(
    (event: ServerEvent) => {
      switch (event.type) {
        case 'start':
          if (activeRef.current !== event.conversation_id) {
            activeRef.current = event.conversation_id;
            // keep the question just sent on screen while the new chat opens
            setLoaded((l) => (l.id === null ? { id: event.conversation_id, rows: l.rows } : l));
            // A Model or Effort picked before the first question goes with the new chat.
            const id = event.conversation_id;
            setPicked((p) => (p && p.chat === null ? { ...p, chat: id } : p));
            setEffortPick((e) => (e && e.chat === null ? { ...e, chat: id } : e));
            onOpenRef.current(event.conversation_id);
          }
          asked.started(event.conversation_id, event.user_message_id);
          setPending({ ...EMPTY_PENDING });
          break;
        case 'compacting':
          setPending((p) => (p ? { ...p, compacting: true } : p));
          break;
        case 'sources':
          setPending((p) => (p ? { ...p, sources: event.sources } : p));
          break;
        case 'memory_saved':
          setPending((p) =>
            p ? { ...p, memories: [...p.memories, { status: event.status, id: event.id, text: event.text }] } : p,
          );
          break;
        case 'delta':
          setPending((p) => (p ? { ...p, compacting: false, text: p.text + event.text } : p));
          break;
        case 'tool_call':
          setPending((p) =>
            p
              ? {
                  ...p,
                  tools: [...p.tools, { id: event.id ?? String(p.tools.length), name: event.name, status: null, preview: '' }],
                }
              : p,
          );
          break;
        case 'tool_confirm':
          setConfirming(event);
          break;
        case 'tool_result':
          setConfirming((c) => (c && c.tool === event.name ? null : c));
          setPending((p) =>
            p
              ? {
                  ...p,
                  tools: p.tools.map((tool) =>
                    tool.id === event.id ? { ...tool, status: event.status, preview: event.preview } : tool,
                  ),
                }
              : p,
          );
          break;
        case 'done':
          asked.ended();
          setPending(null);
          setConfirming(null);
          showMessages(event.conversation_id);
          refreshChats();
          onChanged();
          break;
        case 'error':
          asked.ended();
          setPending(null);
          setConfirming(null);
          setError(
            [errorText(t, event.code, event.kind, event.message), errorReason(t, event.detail, event.status)]
              .filter(Boolean)
              .join(' '),
          );
          if (activeRef.current) showMessages(activeRef.current);
          refreshChats();
          break;
        default:
          break;
      }
    },
    [asked, showMessages, onChanged, t, setError],
  );

  /** The connection dropped mid-answer: nothing more comes over it (RQA1-04). */
  const lose = useCallback(() => {
    if (!asked.drop()) return;
    setConfirming(null);
    setPending((p) => (p ? { ...p, lost: true } : p));
  }, [asked]);

  /** A question that never reached Eve, back in the box it was written in. */
  const putBack = useCallback(
    (sent: Asked) => {
      setDraft((d) => (d ? `${sent.text}\n\n${d}` : sent.text));
      setError(t('chat.lost.missing'));
    },
    [setDraft, setError, t],
  );

  useEffect(() => {
    const back = unsent.current.filter((q) => q.conversationId === activeId);
    unsent.current = unsent.current.filter((q) => q.conversationId !== activeId);
    back.forEach(putBack);
  }, [activeId, putBack]);

  /** Connected again after a drop mid-answer: show what the server has of it. */
  const recover = useCallback(
    () =>
      asked.follow((sent) => {
        const fresh = sent.conversationId === null;
        const waiting = t('chat.lost.waiting');
        const shown = () => activeRef.current === sent.conversationId;
        return {
          listChats: () => projectChats(project.id),
          onRows: (id, rows) => {
            if (fresh && activeRef.current === null) {
              activeRef.current = id;
              onOpenRef.current(id);
            }
            if (shown()) setLoaded({ id, rows });
          },
          onFree: (lost) => {
            setPending(null);
            setConfirming(null);
            refreshChats();
            onChanged();
            if (lost.state === 'missing') {
              if (shown()) {
                setLoaded((l) => ({ ...l, rows: l.rows.filter((m) => m.id > 0) }));
                putBack(sent);
              } else {
                unsent.current.push(sent);
                setError(t('chat.lost.elsewhere'));
              }
            } else if (!shown()) return;
            else if (lost.state !== 'answered') setError(waiting);
            else if (lost.answer.status === 'cancelled') setError(t('chat.lost.cut'));
            else setError((e) => (e === waiting ? null : e));
          },
        };
      }),
    [asked, onChanged, project.id, putBack, setError, t],
  );

  useEffect(() => {
    let active = true;
    const client = new ChatSocket(currentCsrfToken, handleEvent, (state, code) => {
      if (!active) return;
      setConnection(state);
      if (state === 'closed') lose();
      // 1008: this page is not let in again by itself, but it can still read the chat.
      if (state === 'open' || code === 1008) recover();
    });
    socket.current = client;
    client.connect();
    return () => {
      active = false;
      client.close();
      lose(); // the same page may connect anew (another language)
    };
  }, [handleEvent, lose, recover]);

  useEffect(() => {
    bottom.current?.scrollIntoView?.({ block: 'end' });
  }, [loaded, pending]);

  function send(event?: FormEvent) {
    event?.preventDefault();
    const text = draft.trim();
    if (!text || pending) return;
    // The project's provider and tool mode apply on the server when they are not sent; a card
    // picked in the chat box goes with the question ('' = the order of use).
    const card = pick();
    const chosenCard = providers.find((e) => e.id === (card.provider || defaultProvider));
    const shown = chats.find((c) => c.id === activeId);
    const extra = {
      provider: own ? own.provider : undefined,
      model: !own
        ? undefined
        : own.model && own.model !== chosenCard?.default_model
          ? own.model
          : shown?.model
            ? ''
            : undefined,
      effort: chosenCard?.effort && effort ? effort : undefined,
    };
    const ok = socket.current?.send(
      activeId ? { text, conversation_id: activeId, ...extra } : { text, project_id: project.id, ...extra },
    );
    if (!ok) {
      setError(t('chat.error.offline'));
      return;
    }
    setError(null);
    setDraft('');
    setLoaded({
      id: activeId,
      rows: [
        ...messages,
        {
          id: localId(),
          role: 'user',
          content: text,
          provider: null,
          model: null,
          input_tokens: 0,
          output_tokens: 0,
          tokens_estimated: false,
          status: 'complete',
          created_at: new Date().toISOString(),
        },
      ],
    });
    asked.sent({
      text,
      conversationId: activeId,
      before: new Map(messages.map((m) => [m.id, m.created_at])),
      chats: listed.current ? new Set(chats.map((c) => c.id)) : null,
      sentAt: new Date().getTime(),
    });
    setPending({ ...EMPTY_PENDING });
  }

  /** "Dừng": an answer whose connection is gone has nobody to tell, the box is freed at once. */
  function stopAnswer() {
    if (pending?.lost) setPending(null);
    else socket.current?.cancel();
  }

  /** What the next question goes to: a pick, else the open chat's card, else the project's. */
  function pick(): { provider: string; model: string } {
    if (own) return own;
    if (current) return { provider: current.provider ?? '', model: current.model ?? '' };
    return { provider: project.provider ?? '', model: project.model ?? '' };
  }

  function onKey(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) send();
  }

  function answer(approve: boolean, minutes = 0) {
    if (!confirming) return;
    socket.current?.confirm(confirming.id, approve, minutes);
    setConfirming(null);
  }

  async function undo(memory: SavedMemory) {
    try {
      await deleteMemory(project.id, memory.id);
      setUndone((set) => new Set(set).add(memory.id));
      onChanged();
    } catch (err) {
      setError(projectError(err, t));
    }
  }

  async function openPicker() {
    try {
      setPicking(await chatsOutsideProjects());
    } catch (err) {
      setError(projectError(err, t));
    }
  }

  async function moveIn(conversation: Conversation) {
    try {
      await moveChat(conversation.id, project.id);
      setPicking(null);
      refreshChats();
      onChanged();
      onOpen(conversation.id);
    } catch (err) {
      setError(projectError(err, t));
    }
  }

  async function moveOut(conversation: Conversation) {
    const title = conversation.title || t('chat.untitled');
    if (!(await confirm({ body: t('projects.chat.confirmMoveOut', { title }) }))) return;
    try {
      await moveChat(conversation.id, null);
      onOpen(null);
      refreshChats();
      onChanged();
    } catch (err) {
      setError(projectError(err, t));
    }
  }

  const current = chats.find((c) => c.id === activeId) ?? null;
  // A pick holds for the chat it was made in: opening another chat starts from that chat's card.
  const own = picked && picked.chat === activeId ? { provider: picked.provider, model: picked.model } : null;
  const effort = effortPick && effortPick.chat === activeId ? effortPick.level : null;
  const shownCard = pick();
  // The project's own Effort applies to its chats on the project's own card (round 14 D1).
  const projectEffort =
    project.provider && project.provider === shownCard.provider && isEffort(project.effort) ? project.effort : undefined;

  function renderSources(sources: SourceRef[] | undefined) {
    if (!sources || sources.length === 0) return null;
    return (
      <p className="proj-sources">
        <span>{t('projects.chat.sources')}</span>
        {sources.map((s) => (
          <span key={s.document_id} className="proj-source">
            {s.kind === 'note' ? <NotebookText aria-hidden="true" /> : <FileText aria-hidden="true" />}
            {s.name}
            {s.parts.length > 0 && ` (${t('projects.chat.part', { parts: s.parts.join(', ') })})`}
          </span>
        ))}
      </p>
    );
  }

  function renderMemories(memories: SavedMemory[] | undefined) {
    if (!memories || memories.length === 0) return null;
    return memories.map((m) =>
      m.status === 'proposed' ? (
        <p key={m.id || m.text} className="proj-remembered proposed">
          {t('projects.chat.proposed', { text: m.text })} <Link to="/learning">{t('nav.learning')}</Link>
        </p>
      ) : undone.has(m.id) ? (
        <p key={m.id} className="proj-remembered undone">
          {t('projects.chat.undone')}
        </p>
      ) : (
        <p key={m.id} className="proj-remembered">
          <span>{t('projects.chat.remembered', { text: m.text })}</span>
          <button type="button" className="btn-link" onClick={() => void undo(m)}>
            <Undo2 aria-hidden="true" />
            {t('projects.chat.undo')}
          </button>
        </p>
      ),
    );
  }

  const conversation = (
    <div className="messages proj-messages" aria-live="polite">
      {messages.map((m) => (
        <article key={m.id} className={`msg msg-${m.role} msg-${m.status}`}>
          {m.content &&
            (m.role === 'assistant' ? <Markdown text={m.content} /> : <div className="msg-text">{m.content}</div>)}
          {m.role === 'assistant' && (
            <>
              <MessageError message={m} />
              {renderSources(m.meta?.sources)}
              {renderMemories(m.meta?.memories)}
              <MessageFooter message={m} />
            </>
          )}
        </article>
      ))}
      {pending && (
        <article className="msg msg-assistant msg-pending">
          {pending.compacting && <p className="muted">{t('chat.compacting')}</p>}
          {pending.tools.map((tool) => (
            <details key={tool.id} className={`tool tool-${tool.status ?? 'running'}`}>
              <summary>
                {t('chat.toolUsed', { name: tool.name })} · {t(`chat.toolStatus.${tool.status ?? 'running'}`)}
              </summary>
              {tool.preview && <pre>{tool.preview}</pre>}
            </details>
          ))}
          {pending.text ? <Markdown text={pending.text} /> : <div className="msg-text">…</div>}
          {renderSources(pending.sources)}
          {renderMemories(pending.memories)}
        </article>
      )}
      <div ref={bottom} />
    </div>
  );
  const question = confirming && (
    <div className="confirm" role="alertdialog" aria-labelledby="proj-confirm-title">
      <h3 id="proj-confirm-title">
        {confirming.service
          ? t('chat.confirm.serviceTitle', { service: confirming.service })
          : t('chat.confirm.title', { name: confirming.tool })}
      </h3>
      {confirming.untrusted && <p>{t('chat.confirm.untrusted')}</p>}
      <p>{confirming.service ? t('chat.confirm.serviceHelp') : confirming.description}</p>
      <p className="muted">
        {confirming.source} · {t(`tools.levels.${confirming.level}`)}
      </p>
      <pre>{confirming.arguments}</pre>
      <div className="confirm-actions">
        <button type="button" onClick={() => answer(true)}>
          {t('chat.confirm.once')}
        </button>
        {confirming.max_minutes > 0 && (
          <button type="button" onClick={() => answer(true, confirming.max_minutes)}>
            {t('chat.confirm.minutes', { count: confirming.max_minutes })}
          </button>
        )}
        <button type="button" onClick={() => answer(false)}>
          {t('chat.confirm.deny')}
        </button>
      </div>
    </div>
  );
  const tools: ComposerToolsProps = {
    providers,
    defaultProvider,
    provider: shownCard.provider,
    model: shownCard.model,
    onPick: (provider, model) => setPicked({ chat: activeId, provider, model }),
    effort,
    baseEffort: projectEffort,
    onEffort: (level) => setEffortPick({ chat: activeId, level }),
    used: contextTokens(messages),
    disabled: pending !== null,
    locale: i18n.language === 'vi' ? 'vi-VN' : 'en-US',
  };

  if (phone) {
    const title = current?.title || (activeId ? t('chat.untitled') : t('projects.chat.newChat'));
    const talking = activeId !== null || pending !== null;
    return (
      <div className="proj-ph-chat" aria-label={t('projects.chat.title')} role="region">
        {talking && (
          <PhoneHead
            title={title}
            sub={project.name}
            back={{ label: t('projects.chat.allChats'), onClick: () => onOpen(null) }}
            bell={false}
            noHelp
            menu={current ? [{ icon: LogOut, label: t('projects.chat.moveOut'), onSelect: () => void moveOut(current) }] : []}
          />
        )}
        <p className={connection === 'open' ? 'visually-hidden' : 'cx-ph-line'} role="status">
          {t(`chat.connection.${connection}`)}
        </p>
        {talking ? (
          conversation
        ) : (
          <div className="proj-ph-chats">
            {chats.length === 0 ? (
              <p className="ph-empty">{t('projects.phone.noChats')}</p>
            ) : (
              <ul className="ph-list">
                {chats.map((c) => (
                  <PhoneItem
                    key={c.id}
                    icon={MessageCircle}
                    title={c.title || t('chat.untitled')}
                    sub={formatWhen(c.updated_at)}
                    onOpen={() => onOpen(c.id)}
                    menu={[{ icon: LogOut, label: t('projects.chat.moveOut'), onSelect: () => void moveOut(c) }]}
                    menuName={c.title || t('chat.untitled')}
                  />
                ))}
              </ul>
            )}
            <button type="button" className={`ph-more${chats.length === 0 ? ' top' : ''}`} aria-haspopup="dialog" onClick={() => void openPicker()}>
              <FolderInput aria-hidden="true" />
              {t('projects.phone.addExisting')}
            </button>
          </div>
        )}
        {question}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <form className="cx-composer" onSubmit={send}>
          <div className="cx-composer-box">
            {providers.length > 0 && (
              <BarButton icon={Cpu} className="quiet" label={t('chat.phone.model')} aria-haspopup="dialog" onClick={() => setModelOpen(true)} />
            )}
            <textarea
              ref={input}
              rows={1}
              value={draft}
              maxLength={32000}
              aria-label={t('projects.chat.placeholder')}
              placeholder={t('projects.chat.placeholder')}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={onKey}
            />
            {pending ? (
              <button type="button" className="cx-send stop" aria-label={t('chat.stop')} onClick={stopAnswer}>
                <Square aria-hidden="true" />
              </button>
            ) : (
              <button type="submit" className="cx-send" aria-label={t('chat.send')} disabled={!draft.trim() || connection !== 'open'}>
                <ArrowUp aria-hidden="true" />
              </button>
            )}
          </div>
        </form>
        {modelOpen && <ModelSheet {...tools} onClose={() => setModelOpen(false)} />}
        {picking && (
          <Sheet title={t('projects.chat.addExisting')} tall onClose={() => setPicking(null)}>
            {picking.length === 0 ? (
              <p className="ph-empty">{t('projects.chat.noOutside')}</p>
            ) : (
              <ul className="ph-list">
                {picking.slice(0, 30).map((c) => (
                  <PhoneItem
                    key={c.id}
                    icon={MessageCircle}
                    title={c.title || t('chat.untitled')}
                    sub={formatWhen(c.updated_at)}
                    onOpen={() => void moveIn(c)}
                  />
                ))}
              </ul>
            )}
          </Sheet>
        )}
      </div>
    );
  }

  return (
    <section className="proj-chat panel" aria-label={t('projects.chat.title')}>
      <div className="proj-chat-head">
        {activeId ? (
          <>
            <button type="button" className="secondary" onClick={() => onOpen(null)}>
              <ArrowLeft aria-hidden="true" />
              {t('projects.chat.allChats')}
            </button>
            <strong className="proj-chat-title">{current?.title || t('chat.untitled')}</strong>
            {current && (
              <button
                type="button"
                className="icon-btn"
                title={t('projects.chat.moveOut')}
                aria-label={t('projects.chat.moveOut')}
                onClick={() => void moveOut(current)}
              >
                <LogOut aria-hidden="true" />
              </button>
            )}
          </>
        ) : (
          <>
            <h2>{t('projects.chat.title')}</h2>
            <span className="spacer" />
            <button type="button" className="secondary" onClick={() => void openPicker()}>
              <FolderInput aria-hidden="true" />
              {t('projects.chat.addExisting')}
            </button>
          </>
        )}
        <span className={`status status-${connection}`} role="status">
          {t(`chat.connection.${connection}`)}
        </span>
      </div>

      {picking && (
        <ChatPicker chats={picking} onMove={(c) => void moveIn(c)} onClose={() => setPicking(null)} />
      )}

      {!activeId && !pending ? (
        <div className="proj-chat-list">
          {chats.length === 0 && <p className="muted">{t('projects.chat.noChats')}</p>}
          <ul>
            {chats.map((c) => (
              <li key={c.id}>
                <button type="button" className="proj-chat-row" onClick={() => onOpen(c.id)}>
                  <MessageSquarePlus aria-hidden="true" />
                  <span className="proj-chat-row-title">{c.title || t('chat.untitled')}</span>
                  <span className="muted">{formatWhen(c.updated_at)}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      ) : (
        conversation
      )}

      {question}

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      <form className="composer" onSubmit={send}>
        <label className="visually-hidden" htmlFor="proj-chat-input">
          {t('projects.chat.placeholder')}
        </label>
        <textarea
          id="proj-chat-input"
          ref={input}
          rows={1}
          value={draft}
          maxLength={32000}
          placeholder={t('projects.chat.placeholder')}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKey}
        />
        {pending ? (
          <button type="button" onClick={stopAnswer}>
            {t('chat.stop')}
          </button>
        ) : (
          <button type="submit" disabled={!draft.trim() || connection !== 'open'}>
            {t('chat.send')}
          </button>
        )}
        {providers.length > 0 && (
          <div className="cx-composer-bar proj-composer-bar">
            <ComposerTools {...tools} />
          </div>
        )}
      </form>
    </section>
  );
}

/** "Đưa hội thoại có sẵn vào dự án": the chats outside every project. The box takes the focus
 *  when it opens, Tab stays inside, Esc closes it and the focus goes back to the button that
 *  opened it (QA7-002). */
function ChatPicker({
  chats,
  onMove,
  onClose,
}: {
  chats: Conversation[];
  onMove: (chat: Conversation) => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const box = useRef<HTMLDivElement>(null);
  useDialogKeys(box, box, onClose);
  return (
    <div ref={box} tabIndex={-1} className="proj-picker" role="dialog" aria-label={t('projects.chat.pickChat')}>
      <p className="muted">{t('projects.chat.pickChat')}</p>
      {chats.length === 0 && <p className="muted">{t('projects.chat.noOutside')}</p>}
      <ul>
        {chats.slice(0, 30).map((c) => (
          <li key={c.id}>
            <span title={c.title || undefined}>{c.title || t('chat.untitled')}</span>
            <span className="muted">{formatWhen(c.updated_at)}</span>
            <button type="button" className="secondary" onClick={() => onMove(c)}>
              {t('projects.chat.move')}
            </button>
          </li>
        ))}
      </ul>
      <button type="button" className="btn-link" onClick={onClose}>
        {t('projects.create.cancel')}
      </button>
    </div>
  );
}
