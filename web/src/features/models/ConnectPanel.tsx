// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "+ Kết nối thêm nhà cung cấp (N)" (round 14 A1-A5, B1, B3, B5; laid out again in M12 D2-10 as
// Trung asked 03/12, after ma_nguon-mau): the providers not connected yet are tiles with
// their logo and name, all in one row (it scrolls sideways on a narrow screen). Picking one opens
// the box below it with the provider's ways to connect: sign in with the account (Claude, ChatGPT),
// paste a token (Claude), an API key (tested before it is saved; DeepSeek first shows where the
// data goes and needs "Tôi đã hiểu"), or a gateway's address. Written for Eve.
import { ChevronDown, ChevronRight, Circle } from 'lucide-react';
import { type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';

import { FieldError, focusFirstInvalid, invalidProps, isWebAddress, RequiredMark } from '../../ui/FieldError';
import { useKept, useKeptNote } from '../../ui/useKept';
import { addAccount, type ModelsCard, orderAccounts, setEndpoint } from './api';
import { AccountRow, type CardActions, KeyForm } from './CardPanel';
import { ChatGPTSignIn } from './ChatGPTSignIn';
import { ClaudeConnect } from './ClaudeConnect';
import { accountStates, moved } from './common';
import { ProviderLogo } from './ProviderLogo';

interface Props {
  cards: ModelsCard[];
  run: CardActions['run'];
  setPage: CardActions['setPage'];
  busy: boolean;
  /** Open from the start (nothing is connected yet). */
  startOpen?: boolean;
}

type Way = 'login' | 'token' | 'key' | 'address';

/** The ways a card connects, the usual one first. */
export function waysOf(card: ModelsCard): Way[] {
  if (card.kind === 'gateway') return ['address'];
  if (card.oauth) return ['login'];
  if (card.kind === 'plan') return ['login', 'token'];
  return ['key'];
}

/** The order of the tiles (owner, 03/12); a card not listed goes after these. Only the tiles:
 * the order of use is the owner's own list. */
const TILE_ORDER = [
  'claude_code',
  'chatgpt',
  'gemini',
  'deepseek',
  'anthropic',
  'openai',
  'openrouter',
  'groq',
  'ollama_cloud',
  'muse',
  'anthropic_compat',
  'openai_compat',
];

function tileRank(id: string): number {
  const at = TILE_ORDER.indexOf(id);
  return at === -1 ? TILE_ORDER.length : at;
}

export function ConnectPanel({ cards: given, run, setPage, busy, startOpen = false }: Props) {
  const { t } = useTranslation();
  const cards = [...given].sort((a, b) => tileRank(a.id) - tileRank(b.id));
  const [open, setOpen] = useKept('models.connect.open', startOpen);
  const [chosen, setChosen] = useKept<string | null>('models.connect.chosen', null);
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
              <div className="md-tiles" role="group" aria-label={t('models.connect.pick')}>
                {cards.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    className={`md-tile${c.id === chosen ? ' on' : ''}`}
                    aria-pressed={c.id === chosen}
                    title={`${c.label} · ${t(`models.kind.${c.kind}`)}`}
                    onClick={() => setChosen(c.id === chosen ? null : c.id)}
                  >
                    <ProviderLogo id={c.id} />
                    <span className="md-tile-name">{c.label}</span>
                  </button>
                ))}
              </div>
            </>
          )}
          {card && (
            <div className="md-connect-form" aria-label={t('models.connect.open', { name: card.label })} role="group">
              <div className="md-connect-head">
                <ProviderLogo id={card.id} />
                <div>
                  <h4>
                    {card.label} <span className="md-kind">{t(`models.kind.${card.kind}`)}</span>
                  </h4>
                  <p className="muted small md-connect-status">
                    <Circle aria-hidden="true" />
                    {card.accounts.length > 0 ? t('models.connect.off') : t('models.connect.status')}
                  </p>
                </div>
              </div>
              {card.accounts.length > 0 && <SavedAccounts card={card} run={run} setPage={setPage} busy={busy} />}
              <ConnectForm key={card.id} card={card} run={run} busy={busy} onDone={() => setChosen(null)} />
              <p className="muted small md-connect-order">{t('models.connect.order')}</p>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

/** The keys or accounts saved on a card that is out of the order of use, all switched off (QA1-07):
 * switch one on again or remove it here. */
function SavedAccounts({ card, run, setPage, busy }: CardActions & { card: ModelsCard; busy: boolean }) {
  const { t } = useTranslation();
  const states = accountStates(card);
  const ids = card.accounts.map((a) => a.id);
  return (
    <div className="md-accounts">
      <p className="md-sub">{card.kind === 'plan' ? t('models.account.accounts') : t('models.account.keys')}</p>
      <p className="muted small">{t('models.connect.offHelp')}</p>
      <ul>
        {card.accounts.map((account, index) => (
          <AccountRow
            key={account.id}
            card={card}
            account={account}
            state={states[account.id] ?? 'off'}
            first={index === 0}
            last={index === ids.length - 1}
            busy={busy}
            onMove={(step) => void run(async () => setPage(await orderAccounts(card.id, moved(ids, account.id, step))))}
            run={run}
            setPage={setPage}
          />
        ))}
      </ul>
    </div>
  );
}

function ConnectForm({ card, run, busy, onDone }: { card: ModelsCard; run: CardActions['run']; busy: boolean; onDone: () => void }) {
  const { t } = useTranslation();
  const ways = waysOf(card);
  const [way, setWay] = useKept<Way>(`models.${card.id}.way`, ways[0] ?? 'key');

  return (
    <>
      {card.kind === 'plan' && card.oauth && (
        <p className="md-tos small" role="note">
          {t('models.chatgpt.warn')}
        </p>
      )}
      {ways.length > 1 ? (
        // M12 D2-33: real radio buttons on the same line as the "Cách kết nối" heading.
        <fieldset className="md-ways">
          <legend className="md-sub md-ways-title">{t('models.connect.ways')}</legend>
          {ways.map((w) => (
            <label key={w} className="md-way">
              <input type="radio" name={`way-${card.id}`} value={w} checked={w === way} onChange={() => setWay(w)} />
              {t(`models.connect.way.${w}`)}
            </label>
          ))}
        </fieldset>
      ) : (
        <div className="md-ways">
          <p className="md-sub md-ways-title">{t('models.connect.ways')}</p>
          <p className="md-way-one">{t(`models.connect.way.${way}`)}</p>
        </div>
      )}
      <p className="muted small">{t(`models.connect.wayHelp.${way}`)}</p>
      <CardGuide id={card.id} />
      {way === 'address' && <EndpointForm card={card} run={run} busy={busy} onDone={onDone} />}
      {way === 'login' && card.oauth && <ChatGPTSignIn card={card} run={run} onDone={onDone} />}
      {way === 'login' && !card.oauth && <ClaudeConnect card={card} run={run} onDone={onDone} />}
      {(way === 'key' || way === 'token') && (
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
      )}
    </>
  );
}

/** The steps to connect a provider that has them (Ollama Cloud, Muse), shown with its form. */
function CardGuide({ id }: { id: string }) {
  const { t } = useTranslation();
  const steps = t(`models.guide.${id}`, { returnObjects: true, defaultValue: [] });
  if (!Array.isArray(steps) || steps.length === 0) return null;
  return (
    <div className="md-guide" role="note">
      <p className="md-sub">{t('models.guide.title')}</p>
      <ol>
        {steps.map((step) => (
          <li key={String(step)}>{String(step)}</li>
        ))}
      </ol>
    </div>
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
  const kept = `models.${card.id}.${addressOnly ? 'address' : 'endpoint'}`;
  const [url, setUrl] = useKept(`${kept}.url`, card.endpoint ?? suggested ?? '');
  const prefilled = !card.endpoint && Boolean(suggested) && url === suggested;
  const [key, setKey] = useKept(`${kept}.key`, '');
  const [names, setNames] = useKept(`${kept}.names`, card.custom_models.join(', '));
  const [urlError, setUrlError] = useKeptNote(`${kept}.urlError`, '');
  const [keyError, setKeyError] = useKeptNote(`${kept}.keyError`, '');
  const keyNeeded = !addressOnly && !card.key_optional && !card.connected;
  const models = names
    .split(',')
    .map((n) => n.trim())
    .filter(Boolean)
    .slice(0, 20);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    // UI-048: the button stays pressable; a missing or malformed address says so under the field.
    const urlLabel = addressOnly ? t('models.ollama.url') : t('models.gateway.url');
    const badUrl = !url.trim()
      ? t('common.form.required', { field: urlLabel })
      : isWebAddress(url)
        ? ''
        : t('common.form.url');
    const badKey = keyNeeded && !key.trim() ? t('common.form.required', { field: t('models.gateway.key') }) : '';
    setUrlError(badUrl);
    setKeyError(badKey);
    if (badUrl || badKey) {
      focusFirstInvalid(event.currentTarget);
      return;
    }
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
    <form className="md-form" noValidate onSubmit={(e) => void submit(e)}>
      <label className="md-field">
        <span>
          {addressOnly ? t('models.ollama.url') : t('models.gateway.url')}
          <RequiredMark />
        </span>
        <input
          type="url"
          aria-required="true"
          maxLength={300}
          {...invalidProps('md-url-error', urlError)}
          inputMode="url"
          spellCheck={false}
          placeholder={addressOnly ? t('models.ollama.urlHelp') : 'https://'}
          value={url}
          onChange={(e) => {
            setUrl(e.target.value);
            if (urlError) setUrlError('');
          }}
        />
      </label>
      <FieldError id="md-url-error" text={urlError} />
      {!addressOnly && <p className="muted small">{t('models.gateway.urlHelp')}</p>}
      {prefilled && <p className="muted small">{t('models.ollama.suggested')}</p>}
      {!addressOnly && (
        <>
          <label className="md-field">
            <span>
              {card.key_optional ? t('models.gateway.keyOptional') : t('models.gateway.key')}
              {keyNeeded && <RequiredMark />}
            </span>
            <input
              type="password"
              autoComplete="new-password"
              data-1p-ignore=""
              data-lpignore="true"
              spellCheck={false}
              maxLength={4096}
              aria-required={keyNeeded || undefined}
              {...invalidProps('md-key-error', keyError)}
              value={key}
              onChange={(e) => {
                setKey(e.target.value);
                if (keyError) setKeyError('');
              }}
            />
          </label>
          <FieldError id="md-key-error" text={keyError} />
          {card.connected && <p className="muted small">{t('models.gateway.keyAgain')}</p>}
          <label className="md-field">
            <span>{t('models.gateway.models')}</span>
            <input spellCheck={false} value={names} onChange={(e) => setNames(e.target.value)} />
          </label>
          <p className="muted small">{t('models.gateway.modelsHelp')}</p>
        </>
      )}
      <div className="md-form-actions">
        <button type="button" className="secondary" onClick={onDone}>
          {t('models.cancel')}
        </button>
        <button type="submit" disabled={busy}>
          {busy ? t('models.account.testing') : addressOnly ? t('models.ollama.check') : t('models.account.save')}
        </button>
      </div>
    </form>
  );
}
