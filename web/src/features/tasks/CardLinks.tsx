// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Notes and chats attached to a card (round 10, C4): up to 10, picked by search. A target that
// was deleted stays on the card marked "đã xoá". Opening a link goes to Second Brain or Chat.
import { FileText, MessageCircle, Plus, Search, Unlink, X } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { type Conversation, listConversations } from '../../api';
import { listNotes, type NoteSummary } from '../../brainApi';
import { fold } from '../../notes/search';
import { addCardLink, type CardLink, type LinkKind, removeCardLink } from './api';
import { PhoneItem } from '../../ui/phoneKit';
import { Sheet } from '../../ui/Sheet';
import { usePhone } from '../../ui/usePhone';
import { jobErrorMessage } from './errors';

export const MAX_LINKS = 10;

interface Props {
  cardId: string;
  links: CardLink[];
  onChange: (links: CardLink[]) => void;
}

interface Choice {
  kind: LinkKind;
  target: string;
  title: string;
  detail: string;
}

export function linkHref(link: Pick<CardLink, 'kind' | 'target'>): string {
  return link.kind === 'note'
    ? `/brain?note=${encodeURIComponent(link.target)}`
    : `/chat?c=${encodeURIComponent(link.target)}`;
}

export function CardLinks({ cardId, links, onChange }: Props) {
  const { t } = useTranslation();
  const [adding, setAdding] = useState(false);
  const [query, setQuery] = useState('');
  const [notes, setNotes] = useState<NoteSummary[] | null>(null);
  const [chats, setChats] = useState<Conversation[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const phone = usePhone();

  useEffect(() => {
    if (!adding || notes !== null) return undefined;
    let active = true;
    Promise.all([listNotes().catch(() => []), listConversations('all').catch(() => [])]).then(([n, c]) => {
      if (!active) return;
      setNotes(n);
      setChats(c);
    });
    return () => {
      active = false;
    };
  }, [adding, notes]);

  const choices = useMemo(() => {
    const taken = new Set(links.map((l) => `${l.kind}\n${l.target}`));
    const q = fold(query.trim());
    const all: Choice[] = [
      ...(notes ?? []).map((n) => ({ kind: 'note' as const, target: n.path, title: n.title || n.path, detail: n.path })),
      ...(chats ?? []).map((c) => ({
        kind: 'chat' as const,
        target: c.id,
        title: c.title || t('chat.untitled'),
        detail: t('tasks.links.chats'),
      })),
    ];
    return all
      .filter((c) => !taken.has(`${c.kind}\n${c.target}`))
      .filter((c) => !q || fold(`${c.title} ${c.detail}`).includes(q))
      .slice(0, 12);
  }, [notes, chats, query, links, t]);

  async function add(choice: Choice) {
    try {
      const link = await addCardLink(cardId, choice.kind, choice.target);
      onChange([...links.filter((l) => l.id !== link.id), link]);
      setError(null);
      setQuery('');
      setAdding(false);
    } catch (err) {
      setError(jobErrorMessage(err, t));
    }
  }

  async function remove(link: CardLink) {
    try {
      await removeCardLink(cardId, link.id);
      onChange(links.filter((l) => l.id !== link.id));
    } catch (err) {
      setError(jobErrorMessage(err, t));
    }
  }

  const full = links.length >= MAX_LINKS;
  if (phone)
    return (
      <>
        {links.length > 0 && (
          <ul className="ph-list">
            {links.map((link) => {
              const title = link.title || (link.kind === 'chat' ? t('chat.untitled') : link.target);
              return (
                <PhoneItem
                  key={link.id}
                  icon={link.kind === 'note' ? FileText : MessageCircle}
                  title={link.missing ? <s>{link.target}</s> : title}
                  sub={link.missing ? t('tasks.links.missing') : undefined}
                  to={link.missing ? undefined : linkHref(link)}
                  menu={[{ icon: Unlink, label: t('tasks.phone.unlink'), danger: true, onSelect: () => void remove(link) }]}
                  menuName={title}
                />
              );
            })}
          </ul>
        )}
        {error && <p className="error">{error}</p>}
        {!full && (
          <button type="button" className={`ph-more${links.length === 0 ? ' top' : ''}`} aria-haspopup="dialog" onClick={() => setAdding(true)}>
            <Plus aria-hidden="true" />
            {t('tasks.links.add')}
          </button>
        )}
        {adding && (
          <Sheet
            title={t('tasks.links.add')}
            tall
            onClose={() => {
              setAdding(false);
              setQuery('');
            }}
          >
            <div className="ph-find">
              <Search aria-hidden="true" />
              <input
                type="search"
                aria-label={t('tasks.links.search')}
                placeholder={t('tasks.links.search')}
                value={query}
                maxLength={200}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            {notes === null || choices.length === 0 ? (
              <p className="ph-empty">{notes === null ? t('common.loading') : t('tasks.links.noMatch')}</p>
            ) : (
              <ul className="ph-list">
                {choices.map((c) => (
                  <PhoneItem
                    key={`${c.kind}:${c.target}`}
                    icon={c.kind === 'note' ? FileText : MessageCircle}
                    title={c.title}
                    sub={c.detail}
                    onOpen={() => void add(c)}
                  />
                ))}
              </ul>
            )}
          </Sheet>
        )}
      </>
    );

  return (
    <div className="tk-links">
      {links.length === 0 && !adding && <p className="tk-hint">{t('tasks.links.none')}</p>}
      <ul className="tk-link-list">
        {links.map((link) => {
          const Icon = link.kind === 'note' ? FileText : MessageCircle;
          const title = link.title || (link.kind === 'chat' ? t('chat.untitled') : link.target);
          return (
            <li key={link.id} className={link.missing ? 'missing' : ''}>
              <Icon aria-hidden="true" />
              {link.missing ? (
                <span>
                  <s>{link.target}</s> <span className="tk-missing">({t('tasks.links.missing')})</span>
                </span>
              ) : (
                <Link to={linkHref(link)}>{title}</Link>
              )}
              <button type="button" className="tk-icon" aria-label={t('tasks.links.remove', { title })} onClick={() => void remove(link)}>
                <X aria-hidden="true" />
              </button>
            </li>
          );
        })}
      </ul>
      {error && <p className="error">{error}</p>}
      {adding ? (
        <div className="tk-link-search">
          <input
            autoFocus
            type="search"
            aria-label={t('tasks.links.search')}
            placeholder={t('tasks.links.search')}
            value={query}
            maxLength={200}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') setAdding(false);
            }}
          />
          {notes === null ? (
            <p className="tk-hint">{t('common.loading')}</p>
          ) : choices.length === 0 ? (
            <p className="tk-hint">{t('tasks.links.noMatch')}</p>
          ) : (
            <ul className="tk-link-choices">
              {choices.map((c) => (
                <li key={`${c.kind}:${c.target}`}>
                  <button type="button" onClick={() => void add(c)}>
                    {c.kind === 'note' ? <FileText aria-hidden="true" /> : <MessageCircle aria-hidden="true" />}
                    <span>
                      {c.title}
                      <small>{c.detail}</small>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : full ? (
        <p className="tk-hint">{t('tasks.links.limit', { max: MAX_LINKS })}</p>
      ) : (
        <button type="button" className="tk-chip" onClick={() => setAdding(true)}>
          <Plus aria-hidden="true" />
          {t('tasks.links.add')}
        </button>
      )}
    </div>
  );
}
