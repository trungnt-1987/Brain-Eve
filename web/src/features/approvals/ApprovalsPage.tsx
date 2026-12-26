// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Phê duyệt page (v0.0.3 Đợt 3, 3A): what chatbots at "Toàn quyền" and Team steps wait for.
// An action shows exactly what will run; text that came from an outside person is marked and
// never shown as a link. Duyệt runs that exact call once; Yêu cầu sửa needs a note; Từ chối
// takes an optional reason. Each click carries its own key, so a double click never runs twice.
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';

import { ApiError } from '../../api';
import { PageNote } from '../../shell/phone/PhoneBar';
import { formatDateTime } from '../../ui/datetime';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { type Approval, APPROVALS_CHANGED, type Decision, decideApproval, listApprovals, newClickKey } from './api';
import './i18n';
import './approvals.css';

type Tab = 'pending' | 'done';

function errorText(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

/** A card that stays open (Team) carries a date decades away: that is no deadline to show (QA3-11). */
function expires(at: string): boolean {
  return Date.parse(at) - Date.now() < 366 * 24 * 3600_000;
}

function Item({ item, onDone }: { item: Approval; onDone: () => void }) {
  const { t } = useTranslation();
  const [asking, setAsking] = useKept<'request_changes' | 'reject' | null>(`approval.${item.id}.asking`, null);
  const [note, setNote] = useKept(`approval.${item.id}.note`, '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote(`approval.${item.id}.asking.error`, '');
  // One key per decision on screen: pressing twice sends the same key.
  const [key, setKey] = useState(newClickKey);

  async function decide(decision: Decision, text = '') {
    setBusy(true);
    setError('');
    try {
      await decideApproval(item.id, decision, text, key);
      window.dispatchEvent(new Event(APPROVALS_CHANGED));
      onDone();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setError(t('approvals.already'));
        onDone();
      } else {
        setError(t('approvals.failed', { message: errorText(err) }));
        setKey(newClickKey());
      }
    } finally {
      setBusy(false);
    }
  }

  const open = item.status === 'pending';
  return (
    <li className="ap-item">
      <div className="ap-head">
        <h2>{item.title}</h2>
        <span className="ap-chip">{t(`approvals.kind.${item.kind}`)}</span>
        <span className={`ap-chip st-${item.status}`}>{t(`approvals.status.${item.status}`, item.status)}</span>
        <span className="ap-meta">
          {t('approvals.from', { source: item.source_label })} · {formatDateTime(item.created_at)}
          {open && item.expires_at && expires(item.expires_at) ? ` · ${t('approvals.expires', { when: formatDateTime(item.expires_at) })}` : ''}
        </span>
      </div>
      {item.untrusted && open && <p className="ap-warn">{t('approvals.untrusted')}</p>}
      {item.summary && <p className="ap-summary">{item.summary}</p>}
      {item.tool && (
        <details className="ap-args" open={open}>
          <summary>
            {t('approvals.tool')}: <code>{item.tool}</code> · {t('approvals.arguments')}
          </summary>
          <pre>{item.arguments_preview}</pre>
        </details>
      )}
      {!open && item.note && (
        <p className="ap-meta">
          {t('approvals.note')}: {item.note}
        </p>
      )}
      {!open && item.result && (
        <p className="ap-meta">
          {t('approvals.result')}: {item.result}
        </p>
      )}
      {!open && item.decided_by && item.decided_at && (
        <p className="ap-meta">{t('approvals.decidedBy', { who: item.decided_by, when: formatDateTime(item.decided_at) })}</p>
      )}
      {open && asking === null && (
        <div className="ap-actions">
          <button type="button" className="primary" disabled={busy} onClick={() => void decide('approve')}>
            {t('approvals.approve')}
          </button>
          <button type="button" className="secondary" disabled={busy} onClick={() => setAsking('request_changes')}>
            {t('approvals.requestChanges')}
          </button>
          <button type="button" className="secondary" disabled={busy} onClick={() => setAsking('reject')}>
            {t('approvals.reject')}
          </button>
        </div>
      )}
      {open && asking !== null && (
        <form
          className="ap-note"
          onSubmit={(e) => {
            e.preventDefault();
            void decide(asking, note.trim());
          }}
        >
          <input
            type="text"
            value={note}
            maxLength={500}
            required={asking === 'request_changes'}
            placeholder={asking === 'reject' ? t('approvals.reasonPlaceholder') : t('approvals.notePlaceholder')}
            aria-label={asking === 'reject' ? t('approvals.reasonPlaceholder') : t('approvals.notePlaceholder')}
            onChange={(e) => setNote(e.target.value)}
          />
          <button type="submit" className="primary" disabled={busy || (asking === 'request_changes' && !note.trim())}>
            {asking === 'reject' ? t('approvals.reject') : t('approvals.send')}
          </button>
          <button type="button" className="secondary" disabled={busy} onClick={() => setAsking(null)}>
            {t('approvals.cancel')}
          </button>
        </form>
      )}
      {item.status === 'approved' && (
        <div className="ap-actions">
          <button type="button" className="secondary" disabled={busy} onClick={() => void decide('revoke')}>
            {t('approvals.revoke')}
          </button>
        </div>
      )}
      {error && (
        <p className="ap-error" role="alert">
          {error}
        </p>
      )}
    </li>
  );
}

/** The items of one tab. The bell of the phone layout shows the waiting ones too (v0.1.29). */
function ApprovalsList({ tab, liveVersion = 0 }: { tab: Tab; liveVersion?: number }) {
  const { t } = useTranslation();
  const [items, setItems] = useState<Approval[] | null>(null);
  const [failed, setFailed] = useState(false);
  const phone = usePhone();
  const box = useRef<HTMLUListElement>(null);
  const none = useRef<HTMLParagraphElement>(null);
  const decided = useRef(false);

  const load = useCallback(() => {
    listApprovals(tab)
      .then((r) => {
        setItems(r.items);
        setFailed(false);
      })
      .catch(() => setFailed(true));
  }, [tab]);

  useEffect(load, [load, liveVersion]);

  // Phone: the item that was answered goes away with its button; the focus goes to the next one.
  useEffect(() => {
    if (!decided.current) return;
    decided.current = false;
    if (document.activeElement && document.activeElement !== document.body) return;
    (box.current?.querySelector<HTMLElement>('button:not(:disabled)') ?? none.current)?.focus();
  }, [items]);

  return (
    <>
      {failed && <p className="ap-error">{t('approvals.loadFailed')}</p>}
      {items !== null && items.length === 0 && (
        <p className="ap-meta" ref={none} tabIndex={phone ? -1 : undefined}>{tab === 'pending' ? t('approvals.empty') : t('approvals.emptyDone')}</p>
      )}
      {items !== null && items.length > 0 && (
        <ul className="ap-list" ref={box}>
          {items.map((item) => (
            <Item
              key={`${item.id}-${item.status}`}
              item={item}
              onDone={() => {
                decided.current = phone;
                load();
              }}
            />
          ))}
        </ul>
      )}
    </>
  );
}

export function ApprovalsPage({ liveVersion = 0 }: { liveVersion?: number }) {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const tab: Tab = params.get('tab') === 'done' ? 'done' : 'pending';

  function setTab(next: Tab) {
    const p = new URLSearchParams(params);
    p.set('tab', next);
    setParams(p, { replace: true });
  }

  return (
    <section className="page ap-page">
      <div className="ap-tabs" role="tablist" aria-label={t('approvals.tabs')}>
        {(['pending', 'done'] as Tab[]).map((id) => (
          <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)}>
            {t(`approvals.tab.${id}`)}
          </button>
        ))}
      </div>
      {tab === 'pending' && (
        <PageNote text={t('approvals.intro')}>
          <p className="ap-intro">{t('approvals.intro')}</p>
        </PageNote>
      )}
      <ApprovalsList tab={tab} liveVersion={liveVersion} />
    </section>
  );
}
