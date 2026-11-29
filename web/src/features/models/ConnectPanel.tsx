// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "+ Kết nối thêm nhà cung cấp (N)" (round 14 A1-A5, B1, B3, B5): the cards not connected yet,
// each opening its own form. API cards take a key, tested before it is saved; DeepSeek shows
// where the data goes and needs "Tôi đã hiểu"; gateways take an address, a key and model names;
// Claude Code takes a pasted token ("Kết nối Claude" in the container comes in part c).
// Written for Eve.
import { ChevronDown, ChevronRight, Plug } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { addAccount, type ModelsCard, setEndpoint } from './api';
import { type CardActions, KeyForm } from './CardPanel';

interface Props {
  cards: ModelsCard[];
  run: CardActions['run'];
  busy: boolean;
  /** Open from the start (nothing is connected yet). */
  startOpen?: boolean;
}

export function ConnectPanel({ cards, run, busy, startOpen = false }: Props) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(startOpen);
  const [chosen, setChosen] = useState<string | null>(null);
  const card = cards.find((c) => c.id === chosen) ?? null;

  return (
    <section className="md-section md-connect" aria-labelledby="md-connect-title">
      <button type="button" className="md-fold" aria-expanded={open} onClick={() => setOpen(!open)} id="md-connect-title">
        {open ? <ChevronDown aria-hidden="true" /> : <ChevronRight aria-hidden="true" />}
        <span>{t('models.connect.title', { count: cards.length })}</span>
      </button>
      {open && (
        <div className="md-connect-body">
          {cards.length === 0 ? (
            <p className="muted">{t('models.connect.none')}</p>
          ) : (
            <>
              <p className="muted">{t('models.connect.help')}</p>
              <div className="md-pick" role="group" aria-label={t('models.connect.title', { count: cards.length })}>
                {cards.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    className={`md-pick-btn${c.id === chosen ? ' on' : ''}`}
                    aria-pressed={c.id === chosen}
                    onClick={() => setChosen(c.id === chosen ? null : c.id)}
                  >
                    <span className="md-pick-name">{c.label}</span>
                    <span className="md-kind">{t(`models.kind.${c.kind}`)}</span>
                  </button>
                ))}
              </div>
            </>
          )}
          {card && (
            <div className="md-connect-form" aria-label={t('models.connect.open', { name: card.label })} role="group">
              <h3>{t('models.connect.open', { name: card.label })}</h3>
              <ConnectForm key={card.id} card={card} run={run} busy={busy} onDone={() => setChosen(null)} />
            </div>
          )}
        </div>
      )}
    </section>
  );
}

function ConnectForm({ card, run, busy, onDone }: { card: ModelsCard; run: CardActions['run']; busy: boolean; onDone: () => void }) {
  const { t } = useTranslation();
  if (card.kind === 'gateway') {
    return <EndpointForm card={card} run={run} busy={busy} onDone={onDone} />;
  }
  return (
    <>
      {card.kind === 'plan' && (
        <>
          <p className="md-tos small">{t('models.claudeCode.tos')}</p>
          <div className="md-row-actions">
            <button type="button" className="btn-soft" disabled title={t('models.claudeCode.soon')}>
              <Plug aria-hidden="true" />
              {t('models.claudeCode.connect')}
            </button>
            <span className="md-soon">{t('models.claudeCode.soon')}</span>
          </div>
          <p className="md-sub">{t('models.claudeCode.paste')}</p>
        </>
      )}
      <KeyForm
        card={card}
        notice
        onCancel={onDone}
        onSubmit={async (value, label, expires, ack) => {
          const ok = await run(() => addAccount(card.id, { value, label, expires_at: expires, ack }), t('models.account.added'));
          if (ok) onDone();
          return ok;
        }}
      />
    </>
  );
}

interface EndpointProps {
  card: ModelsCard;
  run: CardActions['run'];
  busy: boolean;
  onDone: () => void;
  /** Ollama: an address only. */
  addressOnly?: boolean;
  /** Filled in while no address is saved, so the owner only presses the button (as in ma_nguon-mau). */
  suggested?: string | null;
}

/** Address (Base URL) of a gateway or of Ollama, with a key and model names for a gateway. */
export function EndpointForm({ card, run, busy, onDone, addressOnly, suggested }: EndpointProps) {
  const { t } = useTranslation();
  const [url, setUrl] = useState(card.endpoint ?? suggested ?? '');
  const prefilled = !card.endpoint && Boolean(suggested) && url === suggested;
  const [key, setKey] = useState('');
  const [names, setNames] = useState(card.custom_models.join(', '));
  const models = names
    .split(',')
    .map((n) => n.trim())
    .filter(Boolean)
    .slice(0, 20);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const ok = await run(
      () => setEndpoint(card.id, { url: url.trim(), key: key.trim() || null, models: addressOnly ? [] : models }),
      t('models.account.added'),
    );
    if (ok) {
      setKey('');
      onDone();
    }
  }

  return (
    <form className="md-form" onSubmit={(e) => void submit(e)}>
      <label className="md-field">
        <span>{addressOnly ? t('models.ollama.url') : t('models.gateway.url')}</span>
        <input
          type="url"
          required
          minLength={8}
          maxLength={300}
          inputMode="url"
          spellCheck={false}
          placeholder={addressOnly ? t('models.ollama.urlHelp') : 'https://'}
          value={url}
          onChange={(e) => setUrl(e.target.value)}
        />
      </label>
      {!addressOnly && <p className="muted small">{t('models.gateway.urlHelp')}</p>}
      {prefilled && <p className="muted small">{t('models.ollama.suggested')}</p>}
      {!addressOnly && (
        <>
          <label className="md-field">
            <span>{card.key_optional ? t('models.gateway.keyOptional') : t('models.gateway.key')}</span>
            <input
              type="password"
              autoComplete="new-password"
              data-1p-ignore=""
              data-lpignore="true"
              spellCheck={false}
              maxLength={4096}
              required={!card.key_optional && !card.connected}
              value={key}
              onChange={(e) => setKey(e.target.value)}
            />
          </label>
          {card.connected && <p className="muted small">{t('models.gateway.keyAgain')}</p>}
          <label className="md-field">
            <span>{t('models.gateway.models')}</span>
            <input spellCheck={false} value={names} onChange={(e) => setNames(e.target.value)} />
          </label>
          <p className="muted small">{t('models.gateway.modelsHelp')}</p>
        </>
      )}
      <div className="md-form-actions">
        <button type="button" className="btn-soft" onClick={onDone}>
          {t('models.cancel')}
        </button>
        <button type="submit" className="btn-primary" disabled={busy || url.trim().length < 8}>
          {busy ? t('models.account.testing') : addressOnly ? t('models.ollama.check') : t('models.account.save')}
        </button>
      </div>
    </form>
  );
}
