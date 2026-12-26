// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Models page (EVE-100, round 14), laid out like ma_nguon-mau's Models page as Trung asked
// (28/11): the "Thứ tự dùng" list (MAIN, then the fallbacks) with each card's Model and Effort
// chips and its keys, the "Model việc nền" block, "+ Kết nối thêm nhà cung cấp (N)" and an
// Ollama tab. Shared by every Brain. Written for Eve from scratch, no code copied.
import { Cloud, Server } from 'lucide-react';
import { type DragEvent, type KeyboardEvent, useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { PageNote } from '../../shell/phone/PhoneBar';
import { PhoneFold, PhoneItem, PhoneTabs } from '../../ui/phoneKit';
import { Said, Sheet } from '../../ui/Sheet';
import { usePhone } from '../../ui/usePhone';
import { getModelsPage, type ModelsCard, type ModelsPageData, setOrder } from './api';
import { BackgroundBlock } from './BackgroundBlock';
import { CardPanel } from './CardPanel';
import { modelsError, moved, roleName } from './common';
import { ConnectPanel, EndpointForm } from './ConnectPanel';
import { OllamaTab } from './OllamaTab';
import { ProviderLogo } from './ProviderLogo';
import './i18n';
import './models.css';

type Tab = 'cloud' | 'local';
const TABS: Tab[] = ['cloud', 'local'];

export function ModelsPage() {
  const { t } = useTranslation();
  const [page, setPage] = useState<ModelsPageData | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [line, setLine] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState<Tab>('cloud');
  const [dragId, setDragId] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [opened, setOpened] = useState<string | null>(null);
  const phone = usePhone();
  const tabs = useRef<Record<Tab, HTMLButtonElement | null>>({ cloud: null, local: null });

  const load = useCallback(async () => {
    try {
      setPage(await getModelsPage());
      setLoadError(false);
    } catch {
      setLoadError(true);
    }
  }, []);

  useEffect(() => {
    let active = true;
    getModelsPage()
      .then((data) => {
        if (active) setPage(data);
      })
      .catch(() => {
        if (active) setLoadError(true);
      });
    return () => {
      active = false;
    };
  }, []);

  /** Run one change, then read the page again; its line or error shows under the tabs. */
  const run = useCallback(
    async <T,>(work: () => Promise<T>, done?: string | ((result: T) => string)): Promise<boolean> => {
      setBusy(true);
      setError(null);
      setLine(null);
      try {
        const result = await work();
        await load();
        if (done) setLine(typeof done === 'function' ? done(result) : done);
        return true;
      } catch (err) {
        setError(modelsError(err, t));
        await load();
        return false;
      } finally {
        setBusy(false);
      }
    },
    [load, t],
  );

  if (!page) {
    return (
      <section className="page models-page">
        <PageNote text={t('models.help')}>
          <p className="muted">{t('models.help')}</p>
        </PageNote>
        {loadError && (
          <Said>
            <p className="error" role="alert">
              {t('models.loadFailed')}
            </p>
          </Said>
        )}
      </section>
    );
  }

  const byId = new Map(page.cards.map((c) => [c.id, c]));
  const ordered = page.order.map((id) => byId.get(id)).filter((c): c is ModelsCard => Boolean(c));
  const waiting = page.cards.filter((c) => !c.connected && c.kind !== 'local');
  const ollama = byId.get('ollama');
  const editingCard = editing ? byId.get(editing) : undefined;

  function reorder(next: string[], id: string) {
    if (next.join() === page?.order.join()) return;
    const card = byId.get(id);
    void run(
      async () => setPage(await setOrder(next)),
      card ? t('models.order.moved', { name: card.label, role: roleName(next.indexOf(id), t) }) : undefined,
    );
  }

  function dropOn(target: string) {
    return (event: DragEvent<HTMLElement>) => {
      event.preventDefault();
      if (!dragId || dragId === target || !page) return;
      const next = page.order.filter((id) => id !== dragId);
      next.splice(page.order.indexOf(target), 0, dragId);
      setDragId(null);
      reorder(next, dragId);
    };
  }

  function tabKeys(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return;
    const next = TABS[(TABS.indexOf(tab) + (event.key === 'ArrowRight' ? 1 : TABS.length - 1)) % TABS.length] ?? 'cloud';
    setTab(next);
    tabs.current[next]?.focus();
    event.preventDefault();
  }

  const cardPanel = (card: ModelsCard, index: number) => (
    <CardPanel
      key={card.id}
      card={card}
      position={index}
      count={ordered.length}
      busy={busy}
      dragging={dragId === card.id}
      onDragStart={(event) => {
        event.dataTransfer.effectAllowed = 'move';
        event.dataTransfer.setData('text/plain', card.id);
        setDragId(card.id);
      }}
      onDragEnd={() => setDragId(null)}
      onDropHere={dropOn(card.id)}
      onMove={(step) => reorder(moved(page.order, card.id, step), card.id)}
      onEditEndpoint={card.kind === 'gateway' ? () => setEditing(card.id) : undefined}
      onMakeMain={() => reorder([card.id, ...page.order.filter((id) => id !== card.id)], card.id)}
      background={page.background}
      run={run}
      setPage={setPage}
    />
  );
  const endpointForm = editingCard && (
    <div className="md-connect-form" role="group" aria-label={t('models.gateway.edit')}>
      <h4>
        {t('models.gateway.edit')}: {editingCard.label}
      </h4>
      <EndpointForm card={editingCard} run={run} busy={busy} onDone={() => setEditing(null)} />
    </div>
  );
  if (phone) {
    // Phone (v0.1.29): one row per provider; its Model, keys and order open from the bottom edge.
    const shown = ordered.find((c) => c.id === opened);
    const said = (error || line) && (
      <div className="md-status ph-said" aria-live="polite">
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {line && <p className="ok-text">{line}</p>}
      </div>
    );
    const connect = (startOpen: boolean) => <ConnectPanel cards={waiting} run={run} setPage={setPage} busy={busy} startOpen={startOpen} />;
    return (
      <section className="page models-page">
        <PageNote text={t('models.help')}>{null}</PageNote>
        <PhoneTabs label={t('models.tabs.label')} tabs={TABS.map((id) => ({ id, label: t(`models.tabs.${id}`) }))} value={tab} onChange={setTab} />
        <Said>{said}</Said>
        {tab === 'cloud' ? (
          <>
            <PageNote text={t('models.order.help')}>{null}</PageNote>
            {ordered.length === 0 && connect(true)}
            {ordered.length > 0 && (
              <>
                <h3 className="ph-h">{t('models.order.title')}</h3>
                <ol className="ph-list">
                  {ordered.map((card, index) => (
                    <PhoneItem
                      key={card.id}
                      mark={<ProviderLogo id={card.id} size="sm" />}
                      title={card.label}
                      sub={[roleName(index, t), card.model ?? card.default_model, t(`models.kind.${card.kind}`)].filter(Boolean).join(' · ')}
                      go
                      onOpen={() => setOpened(card.id)}
                    />
                  ))}
                </ol>
                <h3 className="ph-h">{t('models.phone.rest')}</h3>
                <ul className="ph-list">
                  <PhoneFold
                    title={t('models.background.title')}
                    value={page.background.auto ? t('models.background.auto') : (byId.get(page.background.provider ?? '')?.label ?? '')}
                  >
                    <BackgroundBlock page={page} connected={ordered} run={run} setPage={setPage} busy={busy} />
                  </PhoneFold>
                  <PhoneFold title={t('models.phone.connect')} value={waiting.length} tall>
                    {connect(true)}
                  </PhoneFold>
                </ul>
              </>
            )}
          </>
        ) : (
          ollama && <OllamaTab card={ollama} run={run} setPage={setPage} busy={busy} suggested={page.ollama_suggested ?? null} />
        )}
        {shown && (
          <Sheet
            title={shown.label}
            onClose={() => {
              setOpened(null);
              setEditing(null);
            }}
          >
            <ol className="md-order">{cardPanel(shown, ordered.indexOf(shown))}</ol>
            {endpointForm}
          </Sheet>
        )}
      </section>
    );
  }

  return (
    <section className="page models-page">
      <p className="muted">{t('models.help')}</p>
      <div className="tabs md-tabs" role="tablist" aria-label={t('models.tabs.label')} onKeyDown={tabKeys}>
        {TABS.map((id) => (
          <button
            key={id}
            ref={(el) => {
              tabs.current[id] = el;
            }}
            type="button"
            role="tab"
            id={`md-tab-${id}`}
            aria-controls="md-panel"
            aria-selected={tab === id}
            tabIndex={tab === id ? 0 : -1}
            className="md-tab"
            onClick={() => setTab(id)}
          >
            {id === 'cloud' ? <Cloud aria-hidden="true" /> : <Server aria-hidden="true" />}
            {t(`models.tabs.${id}`)}
          </button>
        ))}
      </div>
      <div className="md-status" aria-live="polite">
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {line && <p className="ok-text">{line}</p>}
      </div>

      <div id="md-panel" role="tabpanel" aria-labelledby={`md-tab-${tab}`} className="md-panel">
        {tab === 'cloud' ? (
          <>
            {/* Nothing connected yet (first visit): the providers come first, already open,
                as in ma_nguon-mau. */}
            {ordered.length === 0 && <ConnectPanel cards={waiting} run={run} setPage={setPage} busy={busy} startOpen />}
            <section className="md-section" aria-labelledby="md-order-title">
              <h3 id="md-order-title">{t('models.order.title')}</h3>
              <p className="muted">{t('models.order.help')}</p>
              {ordered.length === 0 ? (
                <p className="md-empty">{t('models.order.empty')}</p>
              ) : (
                <ol className="md-order">
                  {ordered.map((card, index) => cardPanel(card, index))}
                </ol>
              )}
              {endpointForm}
            </section>
            <BackgroundBlock page={page} connected={ordered} run={run} setPage={setPage} busy={busy} />
            {ordered.length > 0 && <ConnectPanel cards={waiting} run={run} setPage={setPage} busy={busy} />}
          </>
        ) : (
          ollama && <OllamaTab card={ollama} run={run} setPage={setPage} busy={busy} suggested={page.ollama_suggested ?? null} />
        )}
      </div>
    </section>
  );
}
