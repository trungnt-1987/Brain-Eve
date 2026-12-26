// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// One connected card in "Thứ tự dùng" (round 14 B4, C1-C3), laid out like ma_nguon-mau's
// Models page: role (MAIN, Dự phòng N), name, ▲▼ and a drag handle, the Model and Effort chips,
// then its keys or accounts, used from the top down, each with its state and a menu. Written for
// Eve from scratch.
import { ArrowDown, ArrowUp, GripVertical, LogOut, MoreHorizontal, Plus, RotateCw, ShieldCheck, Star, TriangleAlert, Workflow } from 'lucide-react';
import { type DragEvent, type FormEvent, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  addAccount,
  changeKey,
  disconnectCard,
  type ModelsAccount,
  type ModelsBackground,
  type ModelsCard,
  type ModelsPageData,
  orderAccounts,
  patchAccount,
  removeAccount,
  setBackground,
  setCardSetting,
  testCard,
  wakeCard,
} from './api';
import { inDesktop } from '../../desktop/bridge';
import { ClaudeMissing } from '../../desktop/ClaudeWindow';
import { formatTime } from '../../ui/datetime';
import { useDismiss } from '../../ui/useDismiss';
import { FieldError, focusFirstInvalid, invalidProps, RequiredMark } from '../../ui/FieldError';
import { useKept, useKeptNote } from '../../ui/useKept';
import { ChatGPTSignIn } from './ChatGPTSignIn';
import { ClaudeConnect } from './ClaudeConnect';
import { ClaudeSignIn } from './ClaudeSignIn';
import { accountName, accountStates, expiryLine, inOneYear, moved, restLine, roleName } from './common';
import { EffortSelect, ModelChip } from './ModelChip';
import { ProviderLogo } from './ProviderLogo';

export interface CardActions {
  /** Run a change; the page reloads after it and shows its error or its line. */
  run: <T>(work: () => Promise<T>, done?: string | ((result: T) => string)) => Promise<boolean>;
  setPage: (page: ModelsPageData) => void;
}

interface Props extends CardActions {
  card: ModelsCard;
  position: number;
  count: number;
  onMove: (step: -1 | 1) => void;
  dragging: boolean;
  onDragStart: (event: DragEvent<HTMLElement>) => void;
  onDragEnd: () => void;
  onDropHere: (event: DragEvent<HTMLElement>) => void;
  onEditEndpoint?: () => void;
  /** "Đặt làm MAIN" in the card's menu. */
  onMakeMain: () => void;
  background: ModelsBackground;
  busy: boolean;
}

export function CardPanel({
  card,
  position,
  count,
  onMove,
  dragging,
  onDragStart,
  onDragEnd,
  onDropHere,
  onEditEndpoint,
  onMakeMain,
  background,
  run,
  setPage,
  busy,
}: Props) {
  const { t } = useTranslation();
  const [adding, setAdding] = useKept(`models.${card.id}.adding`, false);
  const role = roleName(position, t);
  const plan = card.kind === 'plan';
  const states = accountStates(card);
  const showAccounts = card.kind === 'api' || card.kind === 'plan' || (card.kind === 'gateway' && card.accounts.some((a) => a.has_key));
  const ids = card.accounts.map((a) => a.id);

  function saveCard(model: string | null, effort: string | null) {
    void run(async () => setPage(await setCardSetting(card.id, { model, effort })), t('models.saved'));
  }

  return (
    <li
      className={`md-card${position === 0 ? ' is-main' : ''}${dragging ? ' is-dragging' : ''}`}
      onDragOver={(e) => e.preventDefault()}
      onDrop={onDropHere}
      aria-label={`${role}: ${card.label}`}
    >
      <div className="md-card-head">
        <span
          className="md-grip"
          draggable
          onDragStart={onDragStart}
          onDragEnd={onDragEnd}
          title={t('models.order.drag')}
          aria-hidden="true"
        >
          <GripVertical />
        </span>
        <span className={`md-role${position === 0 ? ' md-role-main' : ''}`}>{role}</span>
        <ProviderLogo id={card.id} size="sm" />
        <h4>{card.label}</h4>
        <span className="md-kind">{t(`models.kind.${card.kind}`)}</span>
        <span className="spacer" />
        <button type="button" className="md-icon" aria-label={t('models.order.up', { name: card.label })} disabled={busy || position === 0} onClick={() => onMove(-1)}>
          <ArrowUp aria-hidden="true" />
        </button>
        <button type="button" className="md-icon" aria-label={t('models.order.down', { name: card.label })} disabled={busy || position === count - 1} onClick={() => onMove(1)}>
          <ArrowDown aria-hidden="true" />
        </button>
        <CardMenu card={card} main={position === 0} background={background} busy={busy} onMakeMain={onMakeMain} run={run} setPage={setPage} />
      </div>

      <div className="md-chips">
        <ModelChip
          cardId={card.id}
          cardLabel={card.label}
          value={card.model}
          defaultModel={card.default_model}
          names={card.kind === 'gateway' ? card.custom_models : undefined}
          disabled={busy}
          onPick={(model) => saveCard(model, card.effort)}
        />
        {card.effort_supported && (
          <EffortSelect cardLabel={card.label} value={card.effort} disabled={busy} onPick={(effort) => saveCard(card.model, effort)} />
        )}
      </div>

      {plan && card.oauth && <p className="md-tos small">{t('models.chatgpt.warn')}</p>}
      {card.notice && card.notice_acked && (
        <p className="md-acked small">
          <ShieldCheck aria-hidden="true" />
          {t('models.notice.acked')}
        </p>
      )}
      {card.kind === 'gateway' && card.endpoint && <p className="md-where small">{card.endpoint}</p>}

      {card.id === 'claude_code' && card.connected && inDesktop() && <ClaudeMissing />}

      {showAccounts && (
        <div className="md-accounts">
          <p className="md-sub">{plan ? t('models.account.accounts') : t('models.account.keys')}</p>
          <ul>
            {card.accounts.map((account, index) => (
              <AccountRow
                key={account.id}
                card={card}
                account={account}
                state={states[account.id] ?? 'ready'}
                first={index === 0}
                last={index === card.accounts.length - 1}
                busy={busy}
                onMove={(step) =>
                  void run(async () => setPage(await orderAccounts(card.id, moved(ids, account.id, step))))
                }
                run={run}
                setPage={setPage}
              />
            ))}
          </ul>
          {plan && card.accounts.length > 1 && <p className="warn-text small">{t('models.account.multiPlan')}</p>}
        </div>
      )}

      {adding && card.oauth && (
        <div className="md-signin-add">
          <ChatGPTSignIn card={card} run={run} askLabel onDone={() => setAdding(false)} onCancel={() => setAdding(false)} />
        </div>
      )}
      {adding && plan && !card.oauth && (
        <div className="md-signin-add">
          <ClaudeConnect card={card} run={run} askLabel onDone={() => setAdding(false)} />
          <p className="md-sub">{t('models.signin.orPaste')}</p>
        </div>
      )}
      {adding && !card.oauth && (
        <KeyForm
          card={card}
          onCancel={() => setAdding(false)}
          onSubmit={async (value, label, expires, ack) => {
            const ok = await run(() => addAccount(card.id, { value, label, expires_at: expires, ack }), t('models.account.added'));
            if (ok) setAdding(false);
            return ok;
          }}
        />
      )}

      <div className="md-card-actions">
        {card.multi && !adding && (
          <button type="button" className="secondary" disabled={busy} onClick={() => setAdding(true)}>
            <Plus aria-hidden="true" />
            {plan ? t('models.account.addAccount') : t('models.account.addKey')}
          </button>
        )}
        <button
          type="button"
          className="secondary"
          disabled={busy}
          onClick={() => void run(() => testCard(card.id), (result) => t('models.retestOk', { count: result.models }))}
        >
          {t('models.retest')}
        </button>
        {card.kind === 'gateway' && onEditEndpoint && (
          <button type="button" className="secondary" disabled={busy} onClick={onEditEndpoint}>
            {t('models.gateway.edit')}
          </button>
        )}
      </div>
    </li>
  );
}

interface MenuProps extends CardActions {
  card: ModelsCard;
  main: boolean;
  background: ModelsBackground;
  busy: boolean;
  onMakeMain: () => void;
}

/** A card's ⋯, as in ma_nguon-mau: Đặt làm MAIN, Dùng lại ngay, Dùng cho việc nền and
 * Ngắt kết nối (asked again first). */
function CardMenu({ card, main, background, busy, onMakeMain, run, setPage }: MenuProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [asking, setAsking] = useState(false);
  const states = accountStates(card);
  const resting = card.accounts.filter((a) => states[a.id] === 'resting');
  const until = resting.map((a) => a.resting_until ?? '').sort().at(-1);
  const onBackground = !background.auto && background.provider === card.id;
  const name = t('models.card.menu', { name: card.label });

  // v0.1.22: a press outside the "..." button and its action row, or Esc, closes it.
  const opener = useRef<HTMLButtonElement | null>(null);
  const panel = useRef<HTMLDivElement | null>(null);
  useDismiss(open && !asking, [opener, panel], (fromKey) => {
    setOpen(false);
    if (fromKey) opener.current?.focus();
  });

  function pick(work: () => void) {
    setOpen(false);
    work();
  }

  return (
    <>
      <button ref={opener} type="button" className="md-icon" aria-label={name} aria-expanded={open} disabled={busy} onClick={() => setOpen(!open)}>
        <MoreHorizontal aria-hidden="true" />
      </button>
      {open && (
        <div ref={panel} className="md-menu md-card-menu" role="group" aria-label={name}>
          {!main && (
            <button type="button" className="secondary" title={t('models.card.makeMainHelp')} onClick={() => pick(onMakeMain)}>
              <Star aria-hidden="true" />
              {t('models.card.makeMain')}
            </button>
          )}
          {until && (
            <button
              type="button"
              className="secondary"
              title={t('models.card.wakeHelp', { time: formatTime(until) })}
              onClick={() => pick(() => void run(async () => setPage(await wakeCard(card.id)), t('models.card.woke', { name: card.label })))}
            >
              <RotateCw aria-hidden="true" />
              {t('models.card.wake')}
            </button>
          )}
          <button
            type="button"
            className="secondary"
            disabled={onBackground}
            aria-pressed={onBackground}
            title={t('models.card.backgroundHelp')}
            onClick={() =>
              pick(
                () =>
                  void run(
                    async () => setPage(await setBackground({ auto: false, provider: card.id, model: null, effort: background.effort })),
                    t('models.card.backgroundSet', { name: card.label }),
                  ),
              )
            }
          >
            <Workflow aria-hidden="true" />
            {onBackground ? t('models.card.backgroundOn') : t('models.card.background')}
          </button>
          <button type="button" className="secondary md-danger-text" onClick={() => pick(() => setAsking(true))}>
            <LogOut aria-hidden="true" />
            {t('models.card.disconnect')}
          </button>
        </div>
      )}
      {asking && (
        <div className="md-confirm md-card-confirm" role="group">
          <span>
            {card.kind === 'gateway' || card.kind === 'local'
              ? t('models.gateway.removeAsk', { name: card.label })
              : t('models.card.disconnectAsk', { name: card.label })}
          </span>
          <button
            type="button"
            className="btn-danger"
            disabled={busy}
            onClick={() => void run(() => disconnectCard(card.id), t('models.card.disconnected', { name: card.label }))}
          >
            {t('models.card.disconnect')}
          </button>
          <button type="button" className="secondary" onClick={() => setAsking(false)}>
            {t('models.cancel')}
          </button>
        </div>
      )}
    </>
  );
}

interface RowProps extends CardActions {
  card: ModelsCard;
  account: ModelsAccount;
  state: ReturnType<typeof accountStates>[string];
  first: boolean;
  last: boolean;
  busy: boolean;
  onMove: (step: -1 | 1) => void;
}

export function AccountRow({ card, account, state, first, last, busy, onMove, run }: RowProps) {
  const { t } = useTranslation();
  const [menu, setMenu] = useState(false);
  // v0.1.22: a press outside the "..." button and its action row, or Esc, closes it.
  const menuOpener = useRef<HTMLButtonElement | null>(null);
  const menuPanel = useRef<HTMLDivElement | null>(null);
  useDismiss(menu, [menuOpener, menuPanel], (fromKey) => {
    setMenu(false);
    if (fromKey) menuOpener.current?.focus();
  });
  const [mode, setMode] = useKept<'key' | 'rename' | 'remove' | 'signin' | 'login' | null>(`models.${card.id}.${account.id}.mode`, null);
  const [label, setLabel] = useKept(`models.${card.id}.${account.id}.label`, account.label);
  const plan = card.kind === 'plan';
  const claude = plan && !card.oauth;
  const name = accountName(account, t, plan);
  const expiry = expiryLine(account, t);
  // The only one the card can use: switched off, the card leaves the order of use (QA1-07).
  const alone = !card.accounts.some((a) => a.id !== account.id && a.enabled && (a.has_key || a.session));
  const stateText =
    state === 'resting' ? restLine(account, t) : t(`models.account.${state}`);

  function pickMode(next: typeof mode) {
    setMenu(false);
    setMode(next);
  }

  function toggle() {
    setMenu(false);
    const done = account.enabled && alone ? t('models.account.offLast', { name, card: card.label }) : t('models.saved');
    void run(() => patchAccount(card.id, account.id, { enabled: !account.enabled }), done);
  }

  async function rename(event: FormEvent) {
    event.preventDefault();
    const ok = await run(() => patchAccount(card.id, account.id, { label: label.trim() }), t('models.saved'));
    if (ok) setMode(null);
  }

  return (
    <li className={`md-acc md-acc-${state}`}>
      <div className="md-acc-line">
        <span className={`md-dot md-dot-${state}`} aria-hidden="true" />
        <span className="md-acc-name">{name}</span>
        {account.hint && account.label && <span className="md-hint">••••{account.hint}</span>}
        <span className="md-acc-state">{stateText}</span>
        {expiry && <span className={`md-exp md-exp-${expiry.level}`}>{expiry.text}</span>}
        {account.session && (
          <span className="md-session">
            {t('models.login.who', {
              email: account.label ? (account.email ?? '') : 'claude.ai',
              plan: account.plan || t('models.login.noPlan'),
            })}
          </span>
        )}
        <span className="spacer" />
        {!card.connected && !account.enabled && (
          <button type="button" className="secondary" disabled={busy} onClick={toggle}>
            {t('models.account.enable')}
          </button>
        )}
        {card.multi && card.accounts.length > 1 && (
          <>
            <button type="button" className="md-icon" aria-label={t('models.account.up', { name })} disabled={busy || first} onClick={() => onMove(-1)}>
              <ArrowUp aria-hidden="true" />
            </button>
            <button type="button" className="md-icon" aria-label={t('models.account.down', { name })} disabled={busy || last} onClick={() => onMove(1)}>
              <ArrowDown aria-hidden="true" />
            </button>
          </>
        )}
        <button
          ref={menuOpener}
          type="button"
          className="md-icon"
          aria-label={t('models.account.menu', { name })}
          aria-expanded={menu}
          disabled={busy}
          onClick={() => setMenu(!menu)}
        >
          <MoreHorizontal aria-hidden="true" />
        </button>
      </div>
      {account.session && account.session_lost && (
        <p className="warn-text small">{account.has_key ? t('models.login.lostToken') : t('models.login.lost')}</p>
      )}
      {menu && (
        <div ref={menuPanel} className="md-menu" role="group" aria-label={t('models.account.menu', { name })}>
          <button type="button" className="secondary" onClick={toggle}>
            {account.enabled ? t('models.account.disable') : t('models.account.enable')}
          </button>
          <button type="button" className="secondary" onClick={() => pickMode('rename')}>
            {t('models.account.rename')}
          </button>
          {claude && (
            <button type="button" className="secondary" onClick={() => pickMode('login')}>
              {account.session ? t('models.login.change') : t('models.login.start')}
            </button>
          )}
          {plan && (
            <button type="button" className="secondary" onClick={() => pickMode('signin')}>
              {card.oauth ? t('models.chatgpt.again') : account.has_key ? t('models.signin.renew') : t('models.login.getBackup')}
            </button>
          )}
          {!card.oauth && (
            <button type="button" className="secondary" onClick={() => pickMode('key')}>
              {plan ? t('models.account.changeToken') : t('models.account.changeKey')}
            </button>
          )}
          <button type="button" className="secondary" onClick={() => pickMode('remove')}>
            {t('models.account.remove')}
          </button>
        </div>
      )}
      {mode === 'rename' && (
        <form className="md-inline" onSubmit={(e) => void rename(e)}>
          <input aria-label={t('models.account.nameLabel')} maxLength={40} value={label} onChange={(e) => setLabel(e.target.value)} />
          <button type="submit" disabled={busy}>
            {t('models.account.rename_save')}
          </button>
          <button type="button" className="secondary" onClick={() => setMode(null)}>
            {t('models.cancel')}
          </button>
        </form>
      )}
      {mode === 'signin' && card.oauth && (
        <ChatGPTSignIn card={card} run={run} account={account} onDone={() => setMode(null)} onCancel={() => setMode(null)} />
      )}
      {mode === 'login' && claude && (
        <ClaudeSignIn
          card={card}
          run={run}
          account={account}
          step="login"
          autoStart
          onDone={() => setMode(null)}
          onCancel={() => setMode(null)}
          onSaved={(saved) => {
            void run(async () => saved, t('models.login.changed', { email: saved.email ?? '' })).then(() => setMode(null));
          }}
        />
      )}
      {mode === 'signin' && !card.oauth && (
        <ClaudeSignIn card={card} run={run} account={account} autoStart onDone={() => setMode(null)} onCancel={() => setMode(null)} />
      )}
      {mode === 'key' && (
        <KeyForm
          card={card}
          change={account.id}
          onCancel={() => setMode(null)}
          onSubmit={async (value, _label, expires, ack) => {
            const ok = await run(() => changeKey(card.id, account.id, { value, expires_at: expires, ack }), t('models.account.added'));
            if (ok) setMode(null);
            return ok;
          }}
        />
      )}
      {mode === 'remove' && (
        <div className="md-confirm" role="group">
          <span>
            {t(
              card.accounts.length > 1 || !card.connected ? 'models.account.removeAsk' : plan ? 'models.account.removeLastPlan' : 'models.account.removeLastAsk',
              { name, card: card.label },
            )}
          </span>
          <button type="button" className="btn-danger" disabled={busy} onClick={() => void run(() => removeAccount(card.id, account.id), t('models.saved'))}>
            {t('models.account.remove')}
          </button>
          <button type="button" className="secondary" onClick={() => setMode(null)}>
            {t('models.cancel')}
          </button>
        </div>
      )}
    </li>
  );
}

interface KeyFormProps {
  card: ModelsCard;
  /** Changing the key of this account: no name. */
  change?: string;
  /** Show the card's notice even once acknowledged (connecting the card). */
  notice?: boolean;
  onCancel?: () => void;
  /** ``ack``: the owner ticked "Tôi đã hiểu" under the card's notice in this form. */
  onSubmit: (value: string, label: string, expires: string | null, ack: boolean) => Promise<boolean>;
}

/** A key or plan token, typed once and never shown again: the field is a password field. Until
 * the card's notice (DeepSeek) is acknowledged, every form that saves a key shows it with its
 * tick box, also on a card connected with ``eve secret set``. */
export function KeyForm({ card, change, notice, onCancel, onSubmit }: KeyFormProps) {
  const { t } = useTranslation();
  const kept = `models.${card.id}.${change ?? 'new'}`;
  const plan = card.kind === 'plan';
  const [value, setValue] = useKept(`${kept}.value`, '');
  const [label, setLabel] = useKept(`${kept}.label`, '');
  const [expires, setExpires] = useKept(`${kept}.expires`, plan ? inOneYear() : '');
  const [busy, setBusy] = useState(false);
  const [ack, setAck] = useKept(`${kept}.ack`, false);
  const [valueError, setValueError] = useKeptNote(`${kept}.valueError`, '');
  const needsAck = Boolean(card.notice) && !card.notice_acked;
  const text = card.notice ? t(`models.notice.${card.id}`, { defaultValue: card.notice }) : null;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (needsAck && !ack) return;
    if (!value.trim()) {
      // UI-049: say what is missing instead of a button locked without a reason.
      setValueError(
        t('common.form.required', { field: plan ? t('models.account.tokenLabel') : t('models.account.keyLabel') }),
      );
      focusFirstInvalid(event.currentTarget);
      return;
    }
    setBusy(true);
    const ok = await onSubmit(value.trim(), label.trim(), plan && expires ? expires : null, needsAck && ack);
    setBusy(false);
    if (ok) setValue('');
  }

  return (
    <form className="md-form" noValidate onSubmit={(e) => void submit(e)}>
      {text && (needsAck || notice) && (
        <div className="md-notice" role="note">
          <TriangleAlert aria-hidden="true" />
          <div>
            <p>{text}</p>
            {needsAck && (
              <label className="md-check">
                <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
                <span>{t('models.notice.ack')}</span>
              </label>
            )}
          </div>
        </div>
      )}
      <label className="md-field">
        <span>
          {plan ? t('models.account.tokenLabel') : t('models.account.keyLabel')}
          <RequiredMark />
        </span>
        {/* new-password: browsers ignore "off" on password fields and offer to keep the key */}
        <input
          type="password"
          autoComplete="new-password"
          data-1p-ignore=""
          data-lpignore="true"
          spellCheck={false}
          aria-required="true"
          maxLength={4096}
          {...invalidProps('md-value-error', valueError)}
          value={value}
          onChange={(e) => {
            setValue(e.target.value);
            if (valueError) setValueError('');
          }}
        />
      </label>
      <FieldError id="md-value-error" text={valueError} />
      {!change && (
        <label className="md-field">
          <span>{t('models.account.nameLabel')}</span>
          <input maxLength={40} placeholder={t('models.account.namePlaceholder')} value={label} onChange={(e) => setLabel(e.target.value)} />
        </label>
      )}
      {plan && (
        <label className="md-field">
          <span>{t('models.account.expiresLabel')}</span>
          <input type="date" value={expires} onChange={(e) => setExpires(e.target.value)} />
        </label>
      )}
      <p className="muted small">{plan ? t('models.claudeCode.pasteHelp') : t('models.account.keyHelp')}</p>
      <div className="md-form-actions">
        {onCancel && (
          <button type="button" className="secondary" onClick={onCancel}>
            {t('models.cancel')}
          </button>
        )}
        <button type="submit" disabled={busy || (needsAck && !ack)}>
          {busy ? t('models.account.testing') : t('models.account.save')}
        </button>
      </div>
    </form>
  );
}
