// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { type FormEvent, type KeyboardEvent, useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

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
import { ChatSocket, type ConnectionState, type ServerEvent } from '../chat/socket';

interface Pending {
  text: string;
  compacting: boolean;
  tools: string[];
}

/** Chat with streaming answers, engine picker, history and full-text search (EVE-022/023). */
export function ChatPage() {
  const { t } = useTranslation();
  const [engines, setEngines] = useState<EngineInfo[]>([]);
  const [engine, setEngine] = useState('');
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState('');
  const [pending, setPending] = useState<Pending | null>(null);
  const [connection, setConnection] = useState<ConnectionState>('connecting');
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const socket = useRef<ChatSocket | null>(null);
  const activeRef = useRef<string | null>(null);
  const bottom = useRef<HTMLDivElement | null>(null);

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
          setPending((p) => (p ? { ...p, tools: [...p.tools, event.name] } : p));
          break;
        case 'done':
          setPending(null);
          void listMessages(event.conversation_id).then((rows) => {
            if (activeRef.current === event.conversation_id) setMessages(rows);
          });
          void refreshConversations();
          break;
        case 'error':
          setPending(null);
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
          <span className={`status status-${connection}`} role="status">
            {t(`chat.connection.${connection}`)}
          </span>
        </div>

        <div className="messages" aria-live="polite">
          {messages.length === 0 && !pending && <p className="muted">{t('chat.empty')}</p>}
          {messages.map((m) => (
            <article key={m.id} className={`msg msg-${m.role} msg-${m.status}`}>
              <div className="msg-text">{m.content}</div>
              {m.role === 'assistant' && (
                <footer className="muted">
                  {m.model} · {m.input_tokens}+{m.output_tokens} tokens
                  {m.tokens_estimated ? ` (${t('chat.estimated')})` : ''}
                  {m.status !== 'complete' ? ` · ${t(`chat.status.${m.status}`)}` : ''}
                </footer>
              )}
            </article>
          ))}
          {pending && (
            <article className="msg msg-assistant msg-pending">
              {pending.compacting && <p className="muted">{t('chat.compacting')}</p>}
              {pending.tools.map((name, i) => (
                <p key={i} className="muted">
                  {t('chat.toolRequested', { name })}
                </p>
              ))}
              <div className="msg-text">{pending.text || '…'}</div>
            </article>
          )}
          <div ref={bottom} />
        </div>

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
