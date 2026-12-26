// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Eve Store (v0.1.24): ready-made assistants and skills. A "Loại" menu (Tất cả, Khuyên dùng,
// Trợ lý, Kỹ năng) and one tab per group. A card opens a confirm screen that shows what the pack would add, its licence and its
// digest, and what is switched off; only then "Cài đặt" writes (one commit of the Brain, so
// "Hoàn tác" works). Installed packs show "Có bản mới", "Cập nhật" and "Gỡ"; there is no bell.
import { ChevronLeft, ChevronRight, Package, RefreshCw, Search, ShieldAlert, Store, Trash2 } from 'lucide-react';
import { type ReactNode, useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { fold } from '../../notes/search';
import { confirm } from '../../ui/confirm';
import { PageNote, PhoneHead } from '../../shell/phone/PhoneBar';
import { PhoneChips, PhoneItem, PhonePickChip, usePart } from '../../ui/phoneKit';
import { Said, Sheet, type SheetEntry } from '../../ui/Sheet';
import { usePhone } from '../../ui/usePhone';
import { SheetDialog } from '../learning/SheetDialog';
import '../tasks/i18n';
import { UndoToasts, useUndo } from '../tasks/UndoToasts';
import {
  getContent,
  getPlan,
  getStore,
  installItem,
  type InstallResult,
  type Localized,
  removeItem,
  revertCommit,
  type StoreItem,
  type StoreListing,
  type StorePlan,
} from './api';
import './i18n';
import './store.css';

type TabId = 'all' | 'featured' | 'agent' | 'skill';
const TABS: readonly TabId[] = ['all', 'featured', 'agent', 'skill'];
const LIST_MAX = 12;
/** Cards per page: 4 rows of 4 on a wide screen (owner 22/12). */
const PAGE_SIZE = 16;
const SHOWN_CODE_MAX = 40;

function inKind(item: StoreItem, tab: TabId): boolean {
  if (tab === 'all') return true;
  return tab === 'featured' ? item.featured : item.kind === tab;
}

/** The groups of the catalog are Vietnamese words; a group not listed here shows as it is. */
const GROUPS_EN: Record<string, string> = {
  'Bán hàng': 'Sales',
  'Bảo mật': 'Security',
  'Chuyên gia ngành': 'Industry experts',
  'Gói nhiều trợ lý': 'Assistant bundles',
  'Lập trình': 'Programming',
  'Nghiên cứu': 'Research',
  'Nhắn tin': 'Messaging',
  'Quản lý': 'Management',
  'Quảng cáo': 'Advertising',
  'Sáng tạo': 'Creative',
  'Trợ lý AI': 'AI assistants',
  'Văn phòng': 'Office',
};
const groupName = (category: string, lang: keyof Localized) => (lang === 'en' ? (GROUPS_EN[category] ?? category) : category);

/** Whether a pack's name, description or group holds the words, accents or not (QA2-15). */
function matches(item: StoreItem, words: string): boolean {
  const { name, description, category } = item;
  return fold(`${name.vi} ${name.en} ${description.vi} ${description.en} ${category} ${groupName(category, 'en')}`).includes(words);
}

function message(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

function megabytes(bytes: number): string {
  return bytes >= 1_000_000 ? `${(bytes / 1_000_000).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1000))} KB`;
}

export function StorePage() {
  const { t, i18n } = useTranslation();
  const phone = usePhone();
  const undo = useUndo();
  const lang: keyof Localized = i18n.language.startsWith('en') ? 'en' : 'vi';
  const [data, setData] = useState<StoreListing | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [tab, setTab] = useState<TabId>('featured');
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState('');
  const [page, setPage] = useState(1);
  const [opening, setOpening] = useState<StoreItem | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(
    async (refresh = false) => {
      setRefreshing(refresh);
      try {
        setData(await getStore(refresh));
        setFailed(null);
      } catch (err) {
        setFailed(t('store.loadFailed', { message: message(err) }));
      } finally {
        setRefreshing(false);
      }
    },
    [t],
  );

  useEffect(() => {
    let live = true;
    getStore()
      .then((rows) => live && setData(rows))
      .catch((err: unknown) => live && setFailed(t('store.loadFailed', { message: message(err) })));
    return () => {
      live = false;
    };
  }, [t]);

  const items = useMemo(() => data?.items ?? [], [data]);
  const inTab = useMemo(() => items.filter((i) => inKind(i, tab)), [items, tab]);
  const categories = useMemo(
    () => [...new Set(inTab.map((i) => i.category).filter(Boolean))].sort((a, b) => groupName(a, lang).localeCompare(groupName(b, lang), lang)),
    [inTab, lang],
  );
  // A group that is gone after a refresh falls back to "Tất cả" instead of leaving an empty grid.
  const activeGroup = categories.includes(category) ? category : '';
  // What the search words match in the chosen kind, over every group: the numbers on the
  // group tabs follow it, so a search made on one group shows where its results are (QA4-012).
  const words = fold(query.trim());
  const matched = useMemo(() => inTab.filter((i) => !words || matches(i, words)), [inTab, words]);
  // The page opens on "Khuyên dùng": say so when "Tất cả" holds more of what was typed (QA2-15).
  const inAll = useMemo(() => (words && tab !== 'all' ? items.filter((i) => matches(i, words)).length : 0), [items, tab, words]);
  const shown = useMemo(
    () =>
      matched
        .filter((i) => !activeGroup || i.category === activeGroup)
        .sort((a, b) => a.name[lang].localeCompare(b.name[lang], lang)),
    [matched, activeGroup, lang],
  );

  function counts(id: TabId): number {
    return items.filter((i) => inKind(i, id)).length;
  }

  const groupCount = (c: string) => matched.filter((i) => !c || i.category === c).length;
  const pages = Math.max(1, Math.ceil(shown.length / PAGE_SIZE));
  const current = Math.min(page, pages);
  const onPage = shown.slice((current - 1) * PAGE_SIZE, current * PAGE_SIZE);

  function done(item: StoreItem, result: InstallResult) {
    setOpening(null);
    setNotice(result.skipped.length > 0 ? t('store.skippedNote', { count: result.skipped.length }) : null);
    const commit = result.commit;
    undo.push({
      text:
        t(result.update ? 'store.updateDone' : 'store.installDone', {
          name: item.name[lang],
        }) + (result.switched_off.length > 0 ? ` ${t('store.switchedOff')}` : ''),
      undo: commit ? () => revertCommit(commit).then(() => load()) : undefined,
    });
    void load();
  }

  /** "Hoàn tác" after "Gỡ": each assistant and skill was one commit, the last one first. */
  async function putBack(commits: string[]) {
    try {
      for (const sha of [...commits].reverse()) await revertCommit(sha);
    } finally {
      await load();
    }
  }

  async function remove(item: StoreItem) {
    const name = item.name[lang];
    const ok = await confirm({
      title: t('store.removeConfirmTitle', { name }),
      body: t('store.removeConfirm'),
      confirmLabel: t('store.remove'),
      tone: 'danger',
    });
    if (!ok) return;
    setBusy(item.id);
    try {
      const result = await removeItem(item.id);
      const kept = result.kept.map((k) => k.slug).join(', ');
      undo.push({
        text: kept ? t('store.removedKept', { name, kept }) : t('store.removed', { name }),
        undo: result.commits?.length ? () => putBack(result.commits ?? []) : undefined,
      });
      setNotice(null);
      await load();
    } catch (err) {
      setNotice(t('store.removeFailed', { message: message(err) }));
    } finally {
      setBusy(null);
    }
  }

  const pick = (id: TabId) => {
    setTab(id);
    setCategory('');
    setPage(1);
  };
  const more = inAll > matched.length && t('store.moreInAll', { count: inAll, kind: t('store.tab.all') });
  const dialogs = (
    <>
      {opening && <InstallDialog item={opening} lang={lang} onClose={() => setOpening(null)} onDone={done} />}
      <UndoToasts undo={undo} />
    </>
  );

  if (phone) {
    return (
      <section className="page" aria-label="Eve Store">
        <PhoneHead
          search={{ value: query, onChange: setQuery, label: t('store.search') }}
          menu={[{ icon: RefreshCw, label: t('store.refresh'), disabled: refreshing, onSelect: () => void load(true) }]}
        />
        <PageNote text={t('store.intro')}>{null}</PageNote>
        {data?.source === 'bundled' ? <PageNote text={t(data.error ? 'store.bundled' : 'store.bundledNoError')}>{null}</PageNote> : null}
        <PhoneChips
          label={t('store.category')}
          value={activeGroup}
          onChange={setCategory}
          chips={['', ...categories].map((c) => ({ id: c, label: groupName(c, lang) || t('store.allGroups'), count: groupCount(c) }))}
          lead={
            <PhonePickChip
              label={t('store.kind')}
              value={tab}
              onChange={pick}
              options={TABS.map((id) => ({ value: id, label: `${t(`store.tab.${id}`)} (${counts(id)})` }))}
            />
          }
        />
        {failed ?? notice ? (
          <Said>
            <p className="error" role="alert">
              {failed ?? notice}
            </p>
          </Said>
        ) : null}
        {data === null && !failed ? (
          <p className="ph-empty" role="status">
            {t('common.loading')}
          </p>
        ) : null}
        {data !== null && shown.length === 0 ? (
          <p className="ph-empty" role="status">
            {inTab.length === 0
              ? t('store.empty')
              : matched.length === 0
                ? t('store.noMatch')
                : t('store.noMatchHere', { count: matched.length })}
          </p>
        ) : null}
        {shown.length === 0 && matched.length > 0 ? (
          <button type="button" className="ph-more top" onClick={() => setCategory('')}>
            {t('store.showAllGroups')}
          </button>
        ) : null}
        {more ? (
          <button type="button" className="ph-more top" onClick={() => pick('all')}>
            {more}
          </button>
        ) : null}
        <PhonePacks key={`${tab} ${activeGroup}`} items={shown} lang={lang} busy={busy} onOpen={setOpening} onRemove={(item) => void remove(item)} />
        {dialogs}
      </section>
    );
  }

  return (
    <section className="st-page" aria-label="Eve Store">
      <p className="muted st-intro">{t('store.intro')}</p>
      <div className="st-bar">
        <label className="st-search">
          <Search aria-hidden="true" />
          <span className="visually-hidden">{t('store.search')}</span>
          <input
            type="search"
            value={query}
            maxLength={200}
            placeholder={t('store.search')}
            onChange={(e) => {
              setQuery(e.target.value);
              setPage(1);
            }}
          />
        </label>
        <label className="st-cat">
          <span className="visually-hidden">{t('store.kind')}</span>
          <select
            value={tab}
            onChange={(e) => pick(e.target.value as TabId)}
          >
            {TABS.map((id) => (
              <option key={id} value={id}>
                {t(`store.tab.${id}`)} ({counts(id)})
              </option>
            ))}
          </select>
        </label>
        <span className="spacer" />
        <button
          type="button"
          className="secondary st-btn"
          disabled={refreshing}
          onClick={() => void load(true)}
          title={t('store.refresh')}
        >
          <RefreshCw aria-hidden="true" />
          {t('store.refresh')}
        </button>
      </div>
      {/* One tab per group of the chosen kind (owner 21/12): the old "Tất cả nhóm" menu. */}
      <div className="tabs st-tabs" role="tablist" aria-label={t('store.category')}>
        {['', ...categories].map((c) => (
          <button
            key={c || 'all'}
            type="button"
            role="tab"
            aria-selected={activeGroup === c}
            className={activeGroup === c ? 'on' : ''}
            onClick={() => {
              setCategory(c);
              setPage(1);
            }}
          >
            {groupName(c, lang) || t('store.allGroups')} <span className="muted">{groupCount(c)}</span>
          </button>
        ))}
      </div>

      {data?.source === 'bundled' && (
        <p className="muted st-source" role="status">
          {/* The raw reason (often English network text) stays in the tooltip for support. */}
          <span title={data.error || undefined}>{data.error ? t('store.bundled') : t('store.bundledNoError')}</span>
        </p>
      )}
      {failed && (
        <p className="error" role="alert">
          {failed}
        </p>
      )}
      {notice && (
        <p className="error" role="alert">
          {notice}
        </p>
      )}
      {data === null && !failed && (
        <p className="muted" role="status">
          {t('common.loading')}
        </p>
      )}
      {data !== null && inTab.length === 0 && <p className="muted">{t('store.empty')}</p>}
      {data !== null && inTab.length > 0 && shown.length === 0 && matched.length === 0 && (
        <p className="muted">{t('store.noMatch')}</p>
      )}
      {data !== null && shown.length === 0 && matched.length > 0 && (
        <p className="muted" role="status">
          {t('store.noMatchHere', { count: matched.length })}{' '}
          <button
            type="button"
            className="secondary st-btn"
            onClick={() => {
              setCategory('');
              setPage(1);
            }}
          >
            {t('store.showAllGroups')}
          </button>
        </p>
      )}

      {more && (
        <p className="muted" role="status">
          {more}{' '}
          <button type="button" className="secondary st-btn" onClick={() => pick('all')}>
            {t('store.showAll')}
          </button>
        </p>
      )}

      <ul className="st-grid">
        {onPage.map((item) => (
          <li key={item.id} className="st-card">
            <div className="st-head">
              <Package aria-hidden="true" />
              <b title={item.name[lang]}>{item.name[lang]}</b>
            </div>
            <p className="st-desc" title={item.description[lang]}>
              {item.description[lang]}
            </p>
            <p className="st-meta">
              {item.category && <span className="sbadge plain">{groupName(item.category, lang)}</span>}
              <span className="sbadge plain">{item.license}</span>
              <span className="muted">{t(`store.count_${item.kind}`, { count: item.count })}</span>
              {item.tier === 'code' && (
                <span className="sbadge warn plain" title={t('store.hasCodeHint')}>
                  {t('store.hasCode')}
                </span>
              )}
            </p>
            <div className="st-actions">
              {item.installed ? (
                <>
                  <span className="sbadge ok plain">{t('store.installed')}</span>
                  {item.update && <span className="sbadge brand plain">{t('store.newVersion')}</span>}
                  <span className="spacer" />
                  {item.update && (
                    <button
                      type="button"
                      className="st-btn"
                      aria-label={t('store.updateNamed', {
                        name: item.name[lang],
                      })}
                      onClick={() => setOpening(item)}
                    >
                      {t('store.update')}
                    </button>
                  )}
                  <button
                    type="button"
                    className="secondary st-btn"
                    disabled={busy === item.id}
                    aria-label={t('store.removeNamed', {
                      name: item.name[lang],
                    })}
                    onClick={() => void remove(item)}
                  >
                    {t('store.remove')}
                  </button>
                </>
              ) : (
                <>
                  {item.online_only && <span className="muted">{t('store.onlineOnly')}</span>}
                  <span className="spacer" />
                  <button
                    type="button"
                    className="st-btn"
                    disabled={item.online_only}
                    aria-label={t('store.openNamed', { name: item.name[lang] })}
                    onClick={() => setOpening(item)}
                  >
                    {t('store.open')}
                  </button>
                </>
              )}
            </div>
          </li>
        ))}
      </ul>
      {pages > 1 && <Pager page={current} pages={pages} onPage={setPage} />}

      {dialogs}
    </section>
  );
}

/** The packs on a phone, one row each: "Xem" opens the confirm screen, "⋯" updates or removes. */
function PhonePacks({
  items,
  lang,
  busy,
  onOpen,
  onRemove,
}: {
  items: readonly StoreItem[];
  lang: keyof Localized;
  busy: string | null;
  onOpen: (item: StoreItem) => void;
  onRemove: (item: StoreItem) => void;
}) {
  const { t } = useTranslation();
  const { part, more } = usePart(items, 40);
  // A pack with nothing to confirm (installed, or out of reach) opens to be read.
  const [reading, setReading] = useState<StoreItem | null>(null);
  return (
    <>
      {reading && <PackSheet item={reading} lang={lang} onClose={() => setReading(null)} />}
      <ul className="ph-list">
        {part.map((item) => {
          const name = item.name[lang];
          const facts = [t(`store.count_${item.kind}`, { count: item.count }), groupName(item.category, lang), item.tier === 'code' ? t('store.hasCode') : ''];
          if (!item.installed && item.online_only) facts.push(t('store.onlineOnly'));
          const menu: SheetEntry[] = [];
          if (item.update) menu.push({ icon: RefreshCw, label: t('store.update'), onSelect: () => onOpen(item) });
          if (item.installed) menu.push({ icon: Trash2, label: t('store.remove'), danger: true, disabled: busy === item.id, onSelect: () => onRemove(item) });
          const canOpen = item.installed ? item.update : !item.online_only;
          return (
            <PhoneItem
              key={item.id}
              icon={Package}
              title={name}
              sub={facts.filter(Boolean).join(' · ')}
              onOpen={() => (canOpen ? onOpen(item) : setReading(item))}
              openLabel={canOpen ? t(item.installed ? 'store.updateNamed' : 'store.openNamed', { name }) : undefined}
              right={
                canOpen ? (
                  <span className="ph-pill" aria-hidden="true">
                    {t(item.installed ? 'store.update' : 'store.phone.view')}
                  </span>
                ) : item.installed ? (
                  <span className="muted ph-val">{t('store.installed')}</span>
                ) : undefined
              }
              menu={menu}
              menuName={name}
            />
          );
        })}
      </ul>
      {more}
    </>
  );
}

/** What a card of the computer layout says about a pack, for one that opens no confirm screen. */
function PackSheet({ item, lang, onClose }: { item: StoreItem; lang: keyof Localized; onClose: () => void }) {
  const { t } = useTranslation();
  const facts: [string, ReactNode][] = [
    [t('store.category'), groupName(item.category, lang)],
    [t('store.phone.holds'), t(`store.count_${item.kind}`, { count: item.count })],
    [
      t('store.dialog.author'),
      item.author.url ? (
        <a href={item.author.url} target="_blank" rel="noopener noreferrer">
          {item.author.name || item.author.url}
        </a>
      ) : (
        item.author.name
      ),
    ],
    [t('store.dialog.license'), item.license],
    [t('store.dialog.version'), item.installed?.version ?? item.version],
  ];
  return (
    <Sheet title={item.name[lang]} onClose={onClose}>
      <p className="sheet-text">{item.description[lang]}</p>
      {(item.tier === 'code' || (!item.installed && item.online_only)) && (
        <p className="sheet-note">
          {[item.tier === 'code' ? t('store.hasCodeHint') : '', !item.installed && item.online_only ? t('store.onlineOnly') : '']
            .filter(Boolean)
            .join(' ')}
        </p>
      )}
      <dl className="ph-facts">
        {facts
          .filter(([, value]) => value)
          .map(([name, value]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
      </dl>
    </Sheet>
  );
}

/** Page numbers to show: the first, the last and two around the current one. */
function pageList(page: number, pages: number): (number | null)[] {
  const keep = new Set([1, pages, page - 1, page, page + 1].filter((n) => n >= 1 && n <= pages));
  const out: (number | null)[] = [];
  let last = 0;
  for (const n of [...keep].sort((a, b) => a - b)) {
    if (n - last > 1) out.push(null);
    out.push(n);
    last = n;
  }
  return out;
}

function Pager({ page, pages, onPage }: { page: number; pages: number; onPage: (n: number) => void }) {
  const { t } = useTranslation();
  const go = (n: number) => {
    if (n < 1 || n > pages) return;
    onPage(n);
    document.querySelector('.st-page')?.scrollIntoView?.({ block: 'start' });
  };
  return (
    <nav className="st-pager" aria-label={t('store.pages')}>
      <button type="button" className="secondary" aria-disabled={page <= 1} onClick={() => go(page - 1)}>
        <ChevronLeft aria-hidden="true" />
        {t('store.prev')}
      </button>
      {pageList(page, pages).map((n, i) =>
        n === null ? (
          <span key={`gap-${i}`} className="muted" aria-hidden="true">
            …
          </span>
        ) : (
          <button
            key={n}
            type="button"
            className={n === page ? 'on' : 'secondary'}
            aria-current={n === page ? 'page' : undefined}
            aria-label={t('store.pageN', { n })}
            onClick={() => go(n)}
          >
            {n}
          </button>
        ),
      )}
      <button type="button" className="secondary" aria-disabled={page >= pages} onClick={() => go(page + 1)}>
        {t('store.next')}
        <ChevronRight aria-hidden="true" />
      </button>
      <span className="muted st-pager-info">{t('store.pageOf', { page, pages })}</span>
    </nav>
  );
}

/** Characters a reader cannot see (zero-width, direction marks, Unicode tags). */
const HIDDEN = /[\u061c\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u{e0000}-\u{e007f}]/gu;

/** Shows hidden characters as \u{...} so a script cannot hide anything from the reader. */
function visible(text: string): string {
  return text.replace(HIDDEN, (ch) => `\\u{${(ch.codePointAt(0) ?? 0).toString(16)}}`);
}

/** "Xem nội dung": one file of the pack, fetched when opened, shown as plain text (SEC-01). */
function Peek({ itemId, path, label }: { itemId: string; path: string; label: string }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const boxId = useId();

  function toggle() {
    const next = !open;
    setOpen(next);
    if (next && text === null) {
      setFailed(null);
      getContent(itemId, path)
        .then((r) => setText(r.text))
        .catch((err: unknown) => setFailed(t('store.dialog.peekFailed', { message: message(err) })));
    }
  }

  return (
    <>
      <button
        type="button"
        className="btn-link st-peek"
        aria-expanded={open}
        aria-controls={boxId}
        aria-label={t(open ? 'store.dialog.peekHideNamed' : 'store.dialog.peekNamed', { name: label })}
        onClick={toggle}
      >
        {open ? t('store.dialog.peekHide') : t('store.dialog.peek')}
      </button>
      {open && (
        <div id={boxId} className="st-peek-box">
          {failed ? (
            <p className="error" role="alert">
              {failed}
            </p>
          ) : text === null ? (
            <p className="muted" role="status">
              {t('store.dialog.loading')}
            </p>
          ) : (
            <pre tabIndex={0} aria-label={label}>
              {text ? visible(text) : t('store.dialog.peekEmpty')}
            </pre>
          )}
        </div>
      )}
    </>
  );
}

function InstallDialog({
  item,
  lang,
  onClose,
  onDone,
}: {
  item: StoreItem;
  lang: keyof Localized;
  onClose: () => void;
  onDone: (item: StoreItem, result: InstallResult) => void;
}) {
  const { t } = useTranslation();
  const first = useRef<HTMLButtonElement>(null);
  const [plan, setPlan] = useState<StorePlan | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let live = true;
    getPlan(item.id)
      .then((p) => live && setPlan(p))
      .catch((err: unknown) => live && setError(t('store.dialog.failed', { message: message(err) })));
    return () => {
      live = false;
    };
  }, [item.id, t]);

  const entries = plan
    ? [
        ...plan.agents.map((a) => ({
          key: `a-${a.slug}`,
          name: a.name,
          state: a.state,
          kind: 'agent' as const,
          path: `agents/${a.slug}.md`,
        })),
        ...plan.skills.map((s) => ({
          key: `s-${s.slug}`,
          name: s.name,
          state: s.state,
          kind: 'skill' as const,
          path: `skills/${s.slug}/SKILL.md`,
        })),
      ]
    : [];
  const nothing = plan !== null && entries.every((e) => e.state === 'conflict');
  const updating = plan?.installed_version != null;

  async function install() {
    if (!plan) return;
    setSaving(true);
    setError(null);
    try {
      onDone(item, await installItem(item.id, plan.sha256));
    } catch (err) {
      setError(t('store.dialog.installFailed', { message: message(err) }));
      setSaving(false);
    }
  }

  return (
    <SheetDialog
      title={item.name[lang]}
      icon={Store}
      onClose={onClose}
      closeLabel={t('store.close')}
      first={first}
      box="st-dialog"
      body="st-body"
      footClass="st-foot"
      foot={
        <>
          <button type="button" className="secondary" ref={first} onClick={onClose}>
            {t('store.dialog.cancel')}
          </button>
          <button type="button" disabled={!plan || saving || nothing} onClick={() => void install()}>
            {saving ? t('store.dialog.installing') : updating ? t('store.dialog.updateBtn') : t('store.dialog.install')}
          </button>
        </>
      }
    >
      <p>{item.description[lang]}</p>
      {!plan && !error && (
        <p className="muted" role="status">
          {t('store.dialog.loading')}
        </p>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {plan && (
        <>
          <dl className="st-facts">
            <dt>{t('store.dialog.author')}</dt>
            <dd>
              {item.author.url ? (
                <a href={item.author.url} target="_blank" rel="noopener noreferrer">
                  {item.author.name || item.author.url}
                </a>
              ) : (
                item.author.name
              )}
            </dd>
            <dt>{t('store.dialog.license')}</dt>
            <dd>{plan.license}</dd>
            <dt>{t('store.dialog.version')}</dt>
            <dd>
              {updating
                ? t('store.dialog.versionUpdate', {
                    from: plan.installed_version,
                    to: plan.version,
                  })
                : plan.version}
            </dd>
            <dt>{t('store.dialog.size')}</dt>
            <dd>{megabytes(plan.size)}</dd>
            <dt>{t('store.dialog.digest')}</dt>
            <dd>
              <code className="st-digest">{plan.sha256}</code>
              <span className="muted st-hint">{t('store.dialog.digestHint')}</span>
            </dd>
          </dl>

          <h3>{t('store.dialog.adds')}</h3>
          <p className="muted">
            {plan.agents.length > 0 && `${t('store.dialog.addsAgents')}: ${plan.agents.length}`}
            {plan.skills.length > 0 && `${t('store.dialog.addsSkills')}: ${plan.skills.length}`}
          </p>
          <ul className="st-list">
            {entries.slice(0, LIST_MAX).map((e) => (
              <li key={e.key} className={e.state === 'conflict' ? 'off' : ''}>
                <b>{e.name}</b> <span className="muted">{t(`store.dialog.state.${e.state}`)}</span>{' '}
                <Peek itemId={item.id} path={e.path} label={e.name} />
              </li>
            ))}
          </ul>
          {entries.length > LIST_MAX && (
            <details>
              <summary>
                {t('store.dialog.moreItems', {
                  count: entries.length - LIST_MAX,
                })}
              </summary>
              <ul className="st-list">
                {entries.slice(LIST_MAX).map((e) => (
                  <li key={e.key} className={e.state === 'conflict' ? 'off' : ''}>
                    <b>{e.name}</b> <span className="muted">{t(`store.dialog.state.${e.state}`)}</span>{' '}
                    <Peek itemId={item.id} path={e.path} label={e.name} />
                  </li>
                ))}
              </ul>
            </details>
          )}
          {nothing && (
            <p className="error" role="alert">
              {t('store.dialog.allExist')}
            </p>
          )}
          {plan.agents.length > 0 && <p className="muted">{t('store.dialog.agentNote')}</p>}

          {plan.tier === 'code' && (
            <div className="st-code" role="note">
              <b>
                <ShieldAlert aria-hidden="true" /> {t('store.dialog.codeTitle')}
              </b>
              <p>{t('store.dialog.codeBody')}</p>
              <details>
                <summary>
                  {t('store.dialog.codeCount', {
                    count: plan.code_files.length,
                  })}
                </summary>
                <ul className="st-list st-files">
                  {plan.code_files.slice(0, SHOWN_CODE_MAX).map((f) => (
                    <li key={f}>
                      <code>{f}</code> <Peek itemId={item.id} path={`skills/${f}`} label={f} />
                    </li>
                  ))}
                  {plan.code_files.length > SHOWN_CODE_MAX && (
                    <li className="muted">
                      {t('store.dialog.moreItems', {
                        count: plan.code_files.length - SHOWN_CODE_MAX,
                      })}
                    </li>
                  )}
                </ul>
              </details>
              <p className="muted">
                <Link to="/skills">{t('nav.skills')}</Link>
              </p>
            </div>
          )}
          {plan.skipped_files > 0 && (
            <p className="muted">{t('store.dialog.skipped', { count: plan.skipped_files })}</p>
          )}
          {updating && <p className="muted">{t('store.dialog.updateWarn')}</p>}

          <details className="st-license">
            <summary>{t('store.dialog.licenseTitle')}</summary>
            {plan.notice && <pre>{plan.notice}</pre>}
            <pre>{plan.license_text}</pre>
          </details>
        </>
      )}
    </SheetDialog>
  );
}
