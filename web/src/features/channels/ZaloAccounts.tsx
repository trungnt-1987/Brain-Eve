// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Zalo personal accounts of this Brain (M12a, like ma_nguon-mau's "Zalo Agent MCP"): each
// has a nickname the owner chooses, the name Zalo reports and its login state. Every logged-in
// account serves Eve's Zalo tools; the one marked "Chat với Eve" is the one Eve answers through.
import { MessageCircle, Pencil, Plus, QrCode, Trash2 } from 'lucide-react';
import { type ReactNode, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { NameSheet, PhoneItem } from '../../ui/phoneKit';
import { Said, Sheet, type SheetEntry } from '../../ui/Sheet';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import {
  type ZaloAccount,
  chatWithZaloAccount,
  listZaloAccounts,
  removeZaloAccount,
  renameZaloAccount,
} from './api';
import { ZaloLoginDialog, zaloError, zaloReason } from './ZaloLoginDialog';

const DOT: Record<string, string> = {
  logged_in: 'ok',
  qr: 'signin',
  scanned: 'signin',
  error: 'error',
};

export function ZaloAccounts({
  onChanged,
  scanRequest = 0,
  guide,
  owner,
}: {
  onChanged?: () => void;
  /** Goes up each time the channel is switched on: show the QR code when nobody is logged in. */
  scanRequest?: number;
  /** The setup guide, shown under "Thêm tài khoản". */
  guide?: ReactNode;
  /** The owner account field, shown on the same row as "Thêm tài khoản". */
  owner?: ReactNode;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [accounts, setAccounts] = useState<ZaloAccount[] | null>(null);
  const [error, setError] = useKeptNote<string | null>('zalo.dialog.error', null);
  const [dialog, setDialog] = useKept<{ account?: ZaloAccount; auto?: boolean } | null>('zalo.dialog', 
    null,
  );
  const [editing, setEditing] = useKept<string | null>('zalo.renaming', null);
  const [draft, setDraft] = useKept('zalo.name', '');
  const [removing, setRemoving] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function rename(account: ZaloAccount) {
    setError(null);
    setDraft(account.nickname);
    setEditing(account.id);
  }

  const load = useCallback(async () => {
    try {
      setAccounts(await listZaloAccounts());
      setError(null);
    } catch (err) {
      setError(zaloError(err, t));
    }
  }, [t, setError]);

  useEffect(() => {
    let active = true;
    listZaloAccounts()
      .then((next) => {
        if (active) setAccounts(next);
      })
      .catch((err: unknown) => {
        if (active) setError(zaloError(err, t));
      });
    return () => {
      active = false;
    };
  }, [t, setError]);

  // Switched on just now: straight to the QR code, unless an account is logged in already.
  // Each request opens the QR once: a language change (new `t`) does not reopen it.
  const [scanned, setScanned] = useKept('zalo.scanned', 0);
  useEffect(() => {
    if (!scanRequest || scanned === scanRequest) return undefined;
    let active = true;
    listZaloAccounts()
      .then((next) => {
        if (!active) return;
        setScanned(scanRequest);
        setAccounts(next);
        setError(null);
        if (next.some((a) => a.state === 'logged_in')) return;
        setDialog({ account: next.find((a) => a.chat) ?? next[0], auto: true });
      })
      .catch((err: unknown) => {
        if (active) setError(zaloError(err, t));
      });
    return () => {
      active = false;
    };
  }, [scanRequest, scanned, setDialog, setScanned, t, setError]);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      await load();
      onChanged?.();
    } catch (err) {
      setError(zaloError(err, t));
    } finally {
      setBusy(false);
    }
  }

  const title = (a: ZaloAccount) => a.nickname || a.zalo_name || t('channels.zalo.noName');

  const state = (a: ZaloAccount) =>
    t(`channels.zalo.states.${a.state}`, { defaultValue: a.state }) +
    ((a.state === 'error' || a.state === 'logged_out') && a.reason && a.reason !== 'logout' ? ` · ${zaloReason(a.reason, t)}` : '');
  const removeBox = (a: ZaloAccount) => (
    <div className="conn-confirm za-confirm" role="group" aria-label={t('channels.zalo.remove')}>
      <p>{t('channels.zalo.removeAsk', { name: title(a) })}</p>
      <div className="conn-actions">
        <button type="button" className="secondary" onClick={() => setRemoving(null)}>
          {t('channels.cancel')}
        </button>
        <button
          type="button"
          className="btn-danger"
          disabled={busy}
          onClick={() =>
            void run(async () => {
              await removeZaloAccount(a.id);
              setRemoving(null);
            })
          }
        >
          {t('channels.zalo.remove')}
        </button>
      </div>
    </div>
  );
  const loginDialog = dialog && (
    <ZaloLoginDialog
      account={dialog.account}
      autoStart={dialog.auto}
      onClose={() => {
        setDialog(null);
        void load();
        onChanged?.();
      }}
    />
  );

  if (phone) {
    const renamed = accounts?.find((a) => a.id === editing);
    const leaving = accounts?.find((a) => a.id === removing);
    return (
      <section aria-label={t('channels.zalo.accounts')}>
        <h2 className="ph-h">
          {t('channels.zalo.accounts')}
          <button type="button" disabled={busy || accounts === null} onClick={() => setDialog({})}>
            {t('channels.zalo.add')}
          </button>
        </h2>
        {error && !renamed && (
          <Said>
            <p className="error ph-pad" role="alert">
              {error}
            </p>
          </Said>
        )}
        {accounts !== null && accounts.length === 0 && <p className="ph-note">{t('channels.zalo.none')}</p>}
        {accounts !== null && accounts.length > 0 && (
          <ul className="ph-list">
            {accounts.map((a) => {
              const menu: SheetEntry[] = [
                ...(a.state !== 'logged_in'
                  ? [{ icon: QrCode, label: t('channels.zalo.relogin'), onSelect: () => setDialog({ account: a }) }]
                  : a.chat
                    ? []
                    : [
                        {
                          icon: MessageCircle,
                          label: t('channels.zalo.useForChat'),
                          onSelect: () => void run(() => chatWithZaloAccount(a.id)),
                        },
                      ]),
                { icon: Pencil, label: t('channels.zalo.rename'), onSelect: () => rename(a) },
                '-',
                { icon: Trash2, label: t('channels.zalo.remove'), danger: true, onSelect: () => setRemoving(a.id) },
              ];
              return (
                <PhoneItem
                  key={a.id}
                  mark={
                    <span className="za-avatar" aria-hidden="true">
                      {title(a).trim().charAt(0).toUpperCase() || 'Z'}
                    </span>
                  }
                  title={title(a)}
                  sub={[state(a), ...(a.chat ? [t('channels.zalo.chatBadge')] : [])].join(' · ')}
                  wrap
                  right={
                    a.state !== 'logged_in' ? (
                      <button type="button" className="secondary btn-sm" disabled={busy} onClick={() => setDialog({ account: a })}>
                        {t('channels.zalo.relogin')}
                      </button>
                    ) : undefined
                  }
                  menu={menu}
                  menuName={title(a)}
                />
              );
            })}
          </ul>
        )}
        {renamed && (
          <NameSheet
            title={t('channels.zalo.renameOf', { name: title(renamed) })}
            label={t('channels.zalo.dialog.nickname')}
            placeholder={t('channels.zalo.dialog.nicknamePh')}
            start={renamed.nickname}
            text={draft}
            onText={setDraft}
            max={60}
            action={t('channels.zalo.save')}
            error={error}
            onClose={() => setEditing(null)}
            onSave={(name) =>
              void run(async () => {
                await renameZaloAccount(renamed.id, name);
                setEditing(null);
              })
            }
          />
        )}
        {leaving && (
          <Sheet title={t('channels.zalo.removeOf', { name: title(leaving) })} className="fold" onClose={() => setRemoving(null)}>
            <div className="sheet-text ph-one">{removeBox(leaving)}</div>
          </Sheet>
        )}
        {loginDialog}
      </section>
    );
  }

  return (
    <section className="za-list" aria-label={t('channels.zalo.accounts')}>
      <div className="za-top">
        <div className="za-add">
          <button
            type="button"
            className="ch-small"
            disabled={busy || accounts === null}
            onClick={() => setDialog({})}
          >
            <Plus aria-hidden="true" /> {t('channels.zalo.add')}
          </button>
          {guide}
        </div>
        {owner && <div className="za-owner">{owner}</div>}
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {accounts !== null && accounts.length === 0 && (
        <p className="za-empty muted">{t('channels.zalo.none')}</p>
      )}
      {accounts !== null && accounts.length > 0 && (
        <ul className="za-items">
          {accounts.map((a) => (
            <li key={a.id} className="za-item">
              <span className="za-avatar" aria-hidden="true">
                {title(a).trim().charAt(0).toUpperCase() || 'Z'}
              </span>
              <div className="za-main">
                {editing === a.id ? (
                  <form
                    className="za-rename"
                    onSubmit={(e) => {
                      e.preventDefault();
                      void run(async () => {
                        await renameZaloAccount(a.id, draft);
                        setEditing(null);
                      });
                    }}
                  >
                    <input
                      type="text"
                      maxLength={60}
                      autoFocus
                      aria-label={t('channels.zalo.renameOf', { name: title(a) })}
                      value={draft}
                      onChange={(e) => setDraft(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Escape') setEditing(null);
                      }}
                    />
                    <button type="submit" className="ch-small" disabled={busy}>
                      {t('channels.zalo.save')}
                    </button>
                    <button type="button" className="secondary ch-small" onClick={() => setEditing(null)}>
                      {t('channels.cancel')}
                    </button>
                  </form>
                ) : (
                  <p className="za-name">
                    <strong>{title(a)}</strong>
                    {a.nickname && a.zalo_name && (
                      <span className="muted"> · {t('channels.zalo.zaloName', { name: a.zalo_name })}</span>
                    )}
                  </p>
                )}
                <p className="za-meta">
                  <span className={`ch-dot ch-dot-${DOT[a.state] ?? 'off'}`} aria-hidden="true" />
                  <span>{state(a)}</span>
                  {a.chat && (
                    <span className="za-badge">
                      <MessageCircle aria-hidden="true" /> {t('channels.zalo.chatBadge')}
                    </span>
                  )}
                </p>
              </div>
              {editing !== a.id && (
                <div className="za-actions">
                  {a.state !== 'logged_in' && (
                    <button
                      type="button"
                      className="secondary ch-small"
                      disabled={busy}
                      onClick={() => setDialog({ account: a })}
                    >
                      <QrCode aria-hidden="true" /> {t('channels.zalo.relogin')}
                    </button>
                  )}
                  {!a.chat && a.state === 'logged_in' && (
                    <button
                      type="button"
                      className="secondary ch-small"
                      disabled={busy}
                      onClick={() => void run(() => chatWithZaloAccount(a.id))}
                    >
                      {t('channels.zalo.useForChat')}
                    </button>
                  )}
                  <button
                    type="button"
                    className="conn-more-btn"
                    disabled={busy}
                    aria-label={t('channels.zalo.renameOf', { name: title(a) })}
                    title={t('channels.zalo.rename')}
                    onClick={() => rename(a)}
                  >
                    <Pencil aria-hidden="true" /> {t('channels.zalo.rename')}
                  </button>
                  <button
                    type="button"
                    className="conn-more-btn"
                    disabled={busy}
                    aria-label={t('channels.zalo.removeOf', { name: title(a) })}
                    onClick={() => setRemoving(a.id)}
                  >
                    <Trash2 aria-hidden="true" /> {t('channels.zalo.remove')}
                  </button>
                </div>
              )}
              {removing === a.id && (
                removeBox(a)
              )}
            </li>
          ))}
        </ul>
      )}
      {loginDialog}
    </section>
  );
}
