// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { Toolbox } from 'lucide-react';
import { type FormEvent, type KeyboardEvent, useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useLocation, useNavigate } from 'react-router';

import {
  type ChatMessage,
  type Conversation,
  currentCsrfToken,
  deleteConversation,
  type EngineInfo,
  listConversations,
  listEngines,
  listMessages,
  searchMessages,
  type SearchHit,
} from '../api';
import { MessageError, MessageFooter } from '../chat/MessageFooter';
import { ChatSocket, type ConnectionState, type ServerEvent, type ToolMode } from '../chat/socket';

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
}

type ConfirmEvent = Extract<ServerEvent, { type: 'tool_confirm' }>;

const TOOL_MODES: ToolMode[] = ['off', 'readonly', 'safe', 'full'];

/** Chat with streaming answers, engine picker, history and full-text search (EVE-022/023). */
export function ChatPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const [engines, setEngines] = useState<EngineInfo[]>([]);
  const [engine, setEngine] = useState('');
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  // A question typed on the Overview arrives as the draft; the owner still presses Send.
  const [draft, setDraft] = useState(() => {
    const state = location.state as { draft?: unknown } | null;
    return typeof state?.draft === 'string' ? state.draft.slice(0, 4000) : '';
  });
  const [pending, setPending] = useState<Pending | null>(null);
  const [connection, setConnection] = useState<ConnectionState>('connecting');
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [toolMode, setToolMode] = useState<ToolMode>('safe');
  const [confirming, setConfirming] = useState<ConfirmEvent | null>(null);
  const socket = useRef<ChatSocket | null>(null);
  const activeRef = useRef<string | null>(null);
  const bottom = useRef<HTMLDivElement | null>(null);
  const composer = useRef<HTMLTextAreaElement | null>(null);

  // A draft handed over from the Overview: put the cursor at its end and forget the hand-over,
  // so a reload does not fill the box again.
  useEffect(() => {
    if (!(location.state as { draft?: unknown } | null)?.draft) return;
    const box = composer.current;
    if (box) {
      box.focus();
      box.setSelectionRange(box.value.length, box.value.length);
    }
    void navigate(location.pathname, { replace: true, state: null });
  }, [location.pathname, location.state, navigate]);

  useEffect(() => {
    activeRef.current = activeId;
  }, [activeId]);

  const refreshConversations = useCallback(async () => {
    try {
      setConversations(await listConversations());
    } catch {
      // keep the old list; the next action will show an error if the server is down
    }
  }, []);

  const openConversation = useCallback(async (conversation: Conversation | null) => {
    setActiveId(conversation?.id ?? null);
    setError(null);
    setHits(null);
    if (!conversation) {
      setMessages([]);
      return;
    }
    setEngine(conversation.engine);
    setMessages(await listMessages(conversation.id));
  }, []);

  const handleEvent = useCallback(
    (event: ServerEvent) => {
      switch (event.type) {
        case 'start':
          setActiveId(event.conversation_id);
          setPending({ text: '', compacting: false, tools: [] });
          break;
        case 'compacting':
          setPending((p) => (p ? { ...p, compacting: true } : p));
          break;
        case 'delta':
          setPending((p) => (p ? { ...p, compacting: false, text: p.text + event.text } : p));
          break;
        case 'tool_call':
          setPending((p) =>
            p
              ? {
                  ...p,
                  tools: [
                    ...p.tools,
                    { id: event.id ?? String(p.tools.length), name: event.name, status: null, preview: '' },
                  ],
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
          setPending(null);
          setConfirming(null);
          void listMessages(event.conversation_id).then((rows) => {
            if (activeRef.current === event.conversation_id) setMessages(rows);
          });
          void refreshConversations();
          break;
        case 'error':
          setPending(null);
          setConfirming(null);
          setError(t(`chat.error.${event.code}`, { defaultValue: event.message }));
          if (activeRef.current) {
            const id = activeRef.current;
            void listMessages(id).then((rows) => {
              if (activeRef.current === id) setMessages(rows);
            });
          }
          void refreshConversations();
          break;
        default:
          break;
      }
    },
    [refreshConversations, t],
  );

  useEffect(() => {
    let active = true;
    listEngines()
      .then((list) => {
        if (!active) return;
        setEngines(list.engines);
        setEngine((current) => current || list.default);
      })
      .catch(() => undefined);
    listConversations()
      .then((rows) => {
        if (active) setConversations(rows);
      })
      .catch(() => undefined);
    const client = new ChatSocket(currentCsrfToken, handleEvent, (state) => {
      if (active) setConnection(state);
    });
    socket.current = client;
    client.connect();
    return () => {
      active = false;
      client.close();
    };
  }, [handleEvent, refreshConversations]);

  useEffect(() => {
    bottom.current?.scrollIntoView?.({ block: 'end' });
  }, [messages, pending]);

  function send(event?: FormEvent) {
    event?.preventDefault();
    const text = draft.trim();
    if (!text || pending) return;
    const ok = socket.current?.send({
      text,
      conversation_id: activeId ?? undefined,
      engine: engine || undefined,
      tool_mode: toolMode,
    });
    if (!ok) {
      setError(t('chat.error.offline'));
      return;
    }
    setError(null);
    setDraft('');
    setMessages((rows) => [
      ...rows,
      {
        id: -Date.now(),
        role: 'user',
        content: text,
        engine: null,
        model: null,
        input_tokens: 0,
        output_tokens: 0,
        tokens_estimated: false,
        status: 'complete',
        created_at: new Date().toISOString(),
      },
    ]);
    setPending({ text: '', compacting: false, tools: [] });
  }

  function onKey(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      send();
    }
  }

  async function runSearch(event: FormEvent) {
    event.preventDefault();
    if (!query.trim()) {
      setHits(null);
      return;
    }
    setHits(await searchMessages(query.trim()));
  }

  async function remove(conversation: Conversation) {
    if (!window.confirm(t('chat.confirmDelete', { title: conversation.title || t('chat.untitled') }))) {
      return;
    }
    await deleteConversation(conversation.id);
    if (activeId === conversation.id) await openConversation(null);
    await refreshConversations();
  }

  function answer(approve: boolean, minutes = 0) {
    if (!confirming) return;
    socket.current?.confirm(confirming.id, approve, minutes);
    setConfirming(null);
  }

  const selected = engines.find((e) => e.id === engine);

  return (
    <div className="chat">
      <aside className="chat-side">
        <button type="button" onClick={() => void openConversation(null)}>
          {t('chat.new')}
        </button>
        <form className="search" role="search" onSubmit={(e) => void runSearch(e)}>
          <label className="visually-hidden" htmlFor="chat-search">
            {t('chat.search')}
          </label>
          <input
            id="chat-search"
            type="search"
            placeholder={t('chat.search')}
            value={query}
            maxLength={200}
            onChange={(e) => setQuery(e.target.value)}
          />
        </form>
        {hits ? (
          <ul className="hits" aria-label={t('chat.results')}>
            {hits.length === 0 && <li className="muted">{t('chat.noResults')}</li>}
            {hits.map((hit) => (
              <li key={hit.message_id}>
                <button
                  type="button"
                  className="link"
                  onClick={() => {
                    if (hit.project_id) {
                      // project chats open on their project's page (EVE-096)
                      void navigate(`/projects/${hit.project_id}?c=${hit.conversation_id}`);
                      return;
                    }
                    const conversation = conversations.find((c) => c.id === hit.conversation_id);
                    if (conversation) void openConversation(conversation);
                  }}
                >
                  <strong>{hit.conversation_title || t('chat.untitled')}</strong>
                  <span>
                    {hit.snippet.map((part, i) =>
                      part.match ? <mark key={i}>{part.text}</mark> : <span key={i}>{part.text}</span>,
                    )}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <ul className="conversations" aria-label={t('chat.history')}>
            {conversations.map((c) => (
              <li key={c.id} className={c.id === activeId ? 'active' : undefined}>
                <button type="button" className="link" onClick={() => void openConversation(c)}>
                  {c.title || t('chat.untitled')}
                </button>
                <button
                  type="button"
                  className="icon"
                  aria-label={t('chat.delete')}
                  onClick={() => void remove(c)}
                >
                  ×
                </button>
              </li>
            ))}
          </ul>
        )}
      </aside>

      <section className="chat-main" aria-label={t('chat.title')}>
        <div className="chat-toolbar">
          <label>
            {t('chat.engine')}
            <select value={engine} onChange={(e) => setEngine(e.target.value)} disabled={!!pending}>
              {engines.map((e) => (
                <option key={e.id} value={e.id} disabled={!e.configured}>
                  {e.label}
                  {e.configured ? '' : ` (${t('chat.notConfigured')})`}
                </option>
              ))}
            </select>
          </label>
          {selected && <span className="muted">{selected.default_model}</span>}
          <label>
            {t('chat.toolMode')}
            <select
              value={toolMode}
              onChange={(e) => setToolMode(e.target.value as ToolMode)}
              disabled={!!pending}
            >
              {TOOL_MODES.map((mode) => (
                <option key={mode} value={mode}>
                  {t(`chat.toolModes.${mode}`)}
                </option>
              ))}
            </select>
          </label>
          <Link to="/tools" className="chat-tools-link" title={t('tools.manage')} aria-label={t('tools.manage')}>
            <Toolbox aria-hidden="true" />
          </Link>
          <span className={`status status-${connection}`} role="status">
            {t(`chat.connection.${connection}`)}
          </span>
        </div>

        <div className="messages" aria-live="polite">
          {messages.length === 0 && !pending && <p className="muted">{t('chat.empty')}</p>}
          {messages.map((m) => (
            <article key={m.id} className={`msg msg-${m.role} msg-${m.status}`}>
              {m.content && <div className="msg-text">{m.content}</div>}
              {m.role === 'assistant' && (
                <>
                  <MessageError message={m} />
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
                    {t('chat.toolUsed', { name: tool.name })} ·{' '}
                    {t(`chat.toolStatus.${tool.status ?? 'running'}`)}
                  </summary>
                  {tool.preview && <pre>{tool.preview}</pre>}
                </details>
              ))}
              <div className="msg-text">{pending.text || '…'}</div>
            </article>
          )}
          <div ref={bottom} />
        </div>

        {confirming && (
          <div className="confirm" role="alertdialog" aria-labelledby="confirm-title">
            <h3 id="confirm-title">{t('chat.confirm.title', { name: confirming.tool })}</h3>
            <p>{confirming.description}</p>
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
        )}

        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}

        <form className="composer" onSubmit={send}>
          <label className="visually-hidden" htmlFor="chat-input">
            {t('chat.input')}
          </label>
          <textarea
            ref={composer}
            id="chat-input"
            rows={3}
            value={draft}
            maxLength={32000}
            placeholder={t('chat.input')}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onKey}
          />
          {pending ? (
            <button type="button" onClick={() => socket.current?.cancel()}>
              {t('chat.stop')}
            </button>
          ) : (
            <button type="submit" disabled={!draft.trim() || connection !== 'open'}>
              {t('chat.send')}
            </button>
          )}
        </form>
      </section>
    </div>
  );
}
