// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Tài liệu của trợ lý" (v0.1.4): the panel that opens from the Cài đặt tab. What is attached
// here goes with the assistant: every chat with it, and every workflow step that calls it, sees
// it. Four ways to add: a file of the Brain, a file from this computer, a link, a GitHub
// repository (a snapshot each chat reads).
import { FileText, FolderOpen, GitBranch, Link2, Lock, Pin, PinOff, Plus, Search, UploadCloud, X } from 'lucide-react';
import { type DragEvent, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { type FileEntry, searchFiles, uploadFile } from '../files/api';
import { getGitHub, type GitHubRepo, type GitHubStatus, listGitHubRepos } from '../github/api';
import { useDialogKeys } from '../learning/dialog';
import { AgentAvatar } from '../../ui/Mascot';
import { useLeave } from '../../ui/Sheet';
import { useKept, useKeptNote } from '../../ui/useKept';
import {
  addAgentFile,
  addAgentLink,
  addAgentRepo,
  type AgentDetail,
  getAgent,
  pinAsset,
  removeAsset,
  uploadAgentFolder,
} from './api';

type Mode = 'search' | 'upload' | 'link' | 'repo';
const MODES: { id: Mode; icon: typeof Search }[] = [
  { id: 'search', icon: Search },
  { id: 'upload', icon: UploadCloud },
  { id: 'link', icon: Link2 },
  { id: 'repo', icon: GitBranch },
];

const FILES_MAX = 100;

function message(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

export function AgentDocsDrawer({ slug, onClose, onChanged }: { slug: string; onClose: () => void; onChanged: () => void }) {
  const { t } = useTranslation();
  const box = useRef<HTMLDivElement>(null);
  const closeBtn = useRef<HTMLButtonElement>(null);
  const [agent, setAgent] = useState<AgentDetail | null>(null);
  const [adding, setAdding] = useKept(`agent.${slug}.docs.adding`, false);
  const [mode, setMode] = useKept<Mode>(`agent.${slug}.docs.mode`, 'search');
  const [error, setError] = useKeptNote<string | null>(`agent.${slug}.docs.adding.error`, null);
  const [busy, setBusy] = useState<string | null>(null);

  // The text of the link form is only on this page until "Gắn link".
  const [linkTyped, setLinkTyped] = useState(false);
  const leave = useLeave(linkTyped, onClose);
  useDialogKeys(box, closeBtn, leave);

  const load = useCallback(async () => {
    try {
      setAgent(await getAgent(slug));
    } catch (err) {
      setError(message(err));
    }
  }, [slug, setError]);
  useEffect(() => {
    let live = true;
    getAgent(slug)
      .then((detail) => live && setAgent(detail))
      .catch((err: unknown) => live && setError(message(err)));
    return () => {
      live = false;
    };
  }, [slug, setError]);

  async function act(label: string, work: () => Promise<unknown>) {
    setError(null);
    setBusy(label);
    try {
      await work();
      await load();
      onChanged();
    } catch (err) {
      setError(/too many files/i.test(message(err)) ? t('partners.docs.tooMany', { max: FILES_MAX, left: 0 }) : message(err));
      await load();
      onChanged();
    } finally {
      setBusy(null);
    }
  }

  const files = agent?.file_list ?? [];
  const links = agent?.link_list ?? [];
  const repos = agent?.repo_list ?? [];
  const count = files.length + links.length + repos.length;
  const have = new Set(files.map((f) => f.path));

  return createPortal(
    <div className="pt-docs-scrim" onPointerDown={(e) => e.target === e.currentTarget && leave()}>
      <div className="pt-docs" role="dialog" aria-modal="true" aria-labelledby="pt-docs-title" ref={box} tabIndex={-1}>
        <header className="pt-docs-head">
          {agent && <AgentAvatar slug={agent.slug} avatar={agent.avatar} avatarUrl={agent.avatar_url} size={32} />}
          <h2 id="pt-docs-title">{t('partners.docs.title', { name: agent?.name ?? '' })}</h2>
          <button type="button" className="cx-icon" ref={closeBtn} onClick={leave} aria-label={t('partners.docs.close')}>
            <X aria-hidden="true" />
          </button>
        </header>
        <div className="pt-docs-body">
          <div className="pt-docs-scope" role="note">
            <b>{t('partners.docs.scope')}</b>
            <span>{t('partners.docs.scopeSub')}</span>
          </div>
          <p className="muted">{t('partners.docs.attachedNote')}</p>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button type="button" className="pt-dashed" aria-expanded={adding} onClick={() => setAdding((a) => !a)}>
            <Plus aria-hidden="true" />
            {t('partners.docs.add')}
          </button>
          {adding && agent && (
            <div className="pt-docs-form">
              <div className="pt-modes" role="tablist" aria-label={t('partners.docs.add')}>
                {MODES.map(({ id, icon: Icon }) => (
                  <button
                    key={id}
                    type="button"
                    role="tab"
                    className="pt-mode"
                    aria-selected={mode === id}
                    onClick={() => setMode(id)}
                  >
                    <Icon aria-hidden="true" />
                    <span>{t(`partners.docs.modes.${id}`)}</span>
                  </button>
                ))}
              </div>
              {mode === 'search' && (
                <SearchBrain
                  have={have}
                  busy={busy}
                  onPick={(f) => void act('file', () => addAgentFile(slug, f.path, f.name))}
                />
              )}
              {mode === 'upload' && <UploadBox slug={slug} busy={busy} act={act} left={FILES_MAX - files.length} />}
              {mode === 'link' && (
                <LinkForm
                  busy={busy}
                  onTyped={setLinkTyped}
                  onAdd={(url, label) =>
                    act('link', async () => {
                      await addAgentLink(slug, url, label);
                      setAdding(false);
                    })
                  }
                />
              )}
              {mode === 'repo' && (
                <RepoPicker
                  attached={new Set(repos.map((r) => r.repo))}
                  busy={busy}
                  onPick={(r) => void act('repo', () => addAgentRepo(slug, r.full_name))}
                />
              )}
            </div>
          )}
          <h3 className="pt-docs-count">
            {t('partners.docs.listTitle')} <span className="muted">{count}</span>
          </h3>
          {count === 0 && <p className="muted">{t('partners.docs.empty')}</p>}
          <ul className="pt-assets pt-docs-list">
            {repos.map((r) => (
              <li key={r.repo}>
                <GitBranch aria-hidden="true" />
                <span className="pt-doc-name">
                  {r.repo}
                  {r.ref ? `@${r.ref}` : ''}
                </span>
                <button
                  type="button"
                  className="cx-icon"
                  aria-label={t('partners.agent.remove')}
                  title={t('partners.agent.remove')}
                  onClick={() => void act('remove', () => removeAsset(slug, 'repo', r.repo))}
                >
                  <X aria-hidden="true" />
                </button>
              </li>
            ))}
            {files.map((f) => (
              <li key={f.path} className={f.exists ? undefined : 'muted'}>
                <FileText aria-hidden="true" />
                <Link className="pt-doc-name" to={`/brain?note=${encodeURIComponent(f.path)}`} onClick={onClose}>
                  {f.name || f.path}
                </Link>
                {!f.exists && <small>{t('partners.agent.missing')}</small>}
                <button
                  type="button"
                  className="cx-icon"
                  aria-pressed={f.pinned}
                  aria-label={t(f.pinned ? 'partners.agent.unpin' : 'partners.agent.pin')}
                  title={t(f.pinned ? 'partners.agent.unpin' : 'partners.agent.pin')}
                  onClick={() => void act('pin', () => pinAsset(slug, 'file', f.path, !f.pinned))}
                >
                  {f.pinned ? <PinOff aria-hidden="true" /> : <Pin aria-hidden="true" />}
                </button>
                <button
                  type="button"
                  className="cx-icon"
                  aria-label={t('partners.agent.remove')}
                  title={t('partners.agent.remove')}
                  onClick={() => void act('remove', () => removeAsset(slug, 'file', f.path))}
                >
                  <X aria-hidden="true" />
                </button>
              </li>
            ))}
            {links.map((l) => (
              <li key={l.url}>
                <Link2 aria-hidden="true" />
                <a className="pt-doc-name" href={l.url} target="_blank" rel="noopener noreferrer">
                  {l.label || l.url}
                </a>
                <button
                  type="button"
                  className="cx-icon"
                  aria-label={t('partners.agent.remove')}
                  title={t('partners.agent.remove')}
                  onClick={() => void act('remove', () => removeAsset(slug, 'link', l.url))}
                >
                  <X aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
          <p className="muted pt-docs-note">{t('partners.docs.pinNote')}</p>
        </div>
      </div>
    </div>,
    document.body,
  );
}

function SearchBrain({ have, busy, onPick }: { have: Set<string>; busy: string | null; onPick: (f: FileEntry) => void }) {
  const { t } = useTranslation();
  const [query, setQuery] = useState('');
  const [found, setFound] = useState<FileEntry[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const term = query.trim();
    if (term.length < 1) return;
    let live = true;
    const timer = window.setTimeout(() => {
      searchFiles(term, 'name')
        .then((rows) => {
          if (!live) return;
          setFailed(false);
          setFound(rows.filter((r) => r.kind === 'file').slice(0, 20));
        })
        .catch(() => live && setFailed(true));
    }, 280);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [query]);
  const shown = query.trim() ? found : null;
  return (
    <div className="pt-docs-mode">
      <input
        type="search"
        value={query}
        maxLength={200}
        autoFocus
        placeholder={t('partners.docs.searchPh')}
        aria-label={t('partners.docs.searchPh')}
        onChange={(e) => setQuery(e.target.value)}
      />
      {failed && <p className="error">{t('partners.docs.searchFailed')}</p>}
      {shown === null && !failed && <p className="muted pt-center">{t('partners.docs.searchHint')}</p>}
      {shown !== null && shown.length === 0 && <p className="muted pt-center">{t('partners.docs.searchNone')}</p>}
      <ul className="pt-found">
        {(shown ?? []).map((f) => (
          <li key={f.path}>
            <FolderOpen aria-hidden="true" />
            <span className="pt-found-name">
              <b>{f.name}</b>
              <i>{f.path}</i>
            </span>
            <button type="button" className="cx-ghost pt-small" disabled={busy !== null || have.has(f.path)} onClick={() => onPick(f)}>
              {have.has(f.path) ? t('partners.docs.attached') : t('partners.docs.attach')}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function UploadBox({ slug, busy, act, left }: { slug: string; busy: string | null; left: number; act: (label: string, work: () => Promise<unknown>) => Promise<void> }) {
  const { t } = useTranslation();
  const input = useRef<HTMLInputElement>(null);
  const [name, setName] = useState<string | null>(null);
  const [tooMany, setTooMany] = useState<string | null>(null);

  async function send(list: FileList | File[] | null) {
    const files = list ? Array.from(list) : [];
    if (files.length === 0) return;
    if (files.length > left) {
      setTooMany(t('partners.docs.tooMany', { max: FILES_MAX, left: Math.max(0, left) }));
      if (input.current) input.current.value = '';
      return;
    }
    setTooMany(null);
    await act('upload', async () => {
      const folder = (await uploadAgentFolder(slug)).path;
      for (const file of files) {
        setName(file.name);
        const change = await uploadFile(folder, file);
        await addAgentFile(slug, change.path, file.name);
      }
      setName(null);
    });
    setName(null);
    if (input.current) input.current.value = '';
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    void send(event.dataTransfer.files);
  }

  return (
    <div className="pt-docs-mode">
      <input ref={input} type="file" multiple hidden data-testid="agent-doc-input" onChange={(e) => void send(e.target.files)} />
      <button
        type="button"
        className="pt-drop"
        disabled={busy !== null}
        onClick={() => input.current?.click()}
        onDragOver={(e) => e.preventDefault()}
        onDrop={onDrop}
      >
        <UploadCloud aria-hidden="true" />
        {name ? t('partners.docs.uploading', { name }) : t('partners.docs.dropzone')}
      </button>
      {tooMany && (
        <p className="error" role="alert">
          {tooMany}
        </p>
      )}
      <p className="muted">{t('partners.docs.uploadNote', { slug })}</p>
    </div>
  );
}

function LinkForm({
  busy,
  onTyped,
  onAdd,
}: {
  busy: string | null;
  onTyped: (typed: boolean) => void;
  onAdd: (url: string, label: string) => Promise<void>;
}) {
  const { t } = useTranslation();
  const [url, setUrl] = useKept('agent.docs.url', '');
  const [label, setLabel] = useKept('agent.docs.label', '');
  const typed = url.trim() !== '' || label.trim() !== '';
  // Before the next key: a Back pressed right after the first letter asks too.
  useLayoutEffect(() => {
    onTyped(typed);
    return () => onTyped(false);
  }, [onTyped, typed]);
  const ok = /^https?:\/\/\S{3,}$/i.test(url.trim());
  return (
    <form
      className="pt-docs-mode"
      onSubmit={(e) => {
        e.preventDefault();
        if (ok) void onAdd(url.trim(), label.trim()).then(() => (setUrl(''), setLabel('')));
      }}
    >
      <input
        type="url"
        value={url}
        maxLength={2000}
        autoFocus
        placeholder={t('partners.agent.linkUrl')}
        aria-label={t('partners.agent.linkUrl')}
        onChange={(e) => setUrl(e.target.value)}
      />
      <input
        value={label}
        maxLength={120}
        placeholder={t('partners.agent.linkLabel')}
        aria-label={t('partners.agent.linkLabel')}
        onChange={(e) => setLabel(e.target.value)}
      />
      <div className="pt-inline">
        <button type="submit" className="cx-primary pt-small" disabled={!ok || busy !== null}>
          {t('partners.agent.addLink')}
        </button>
      </div>
      <p className="muted">{t('partners.docs.linkNote')}</p>
    </form>
  );
}

function RepoPicker({ attached, busy, onPick }: { attached: Set<string>; busy: string | null; onPick: (r: GitHubRepo) => void }) {
  const { t } = useTranslation();
  const [status, setStatus] = useState<GitHubStatus | null>(null);
  const [query, setQuery] = useState('');
  const [rows, setRows] = useState<GitHubRepo[] | null>(null);
  const [problem, setProblem] = useState(false);

  useEffect(() => {
    let live = true;
    getGitHub()
      .then((answer) => live && setStatus(answer))
      .catch(() => live && setProblem(true));
    return () => {
      live = false;
    };
  }, []);
  const usable = Boolean(status?.connected) && status?.state !== 'rejected';
  useEffect(() => {
    if (!usable) return;
    let live = true;
    const timer = window.setTimeout(() => {
      listGitHubRepos(query)
        .then((answer) => {
          if (!live) return;
          setProblem(false);
          setRows(answer.repos);
        })
        .catch(() => live && setProblem(true));
    }, 250);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [usable, query]);

  if (status && !usable)
    return (
      <div className="pt-docs-mode">
        <p className="muted">{t('partners.docs.repoNotConnected')}</p>
        <Link className="cx-ghost pt-small" to="/connections">
          {t('partners.docs.repoConnect')}
        </Link>
      </div>
    );
  return (
    <div className="pt-docs-mode">
      <input
        type="search"
        value={query}
        maxLength={100}
        placeholder={t('partners.docs.repoSearch')}
        aria-label={t('partners.docs.repoSearch')}
        onChange={(e) => setQuery(e.target.value)}
      />
      {problem && <p className="error">{t('partners.docs.repoFailed')}</p>}
      {!status && !problem && <p className="muted pt-center">{t('common.loading')}</p>}
      {rows !== null && rows.length === 0 && <p className="muted pt-center">{t('partners.docs.searchNone')}</p>}
      <ul className="pt-found">
        {(rows ?? []).slice(0, 30).map((r) => (
          <li key={r.full_name}>
            {r.private ? <Lock aria-hidden="true" /> : <GitBranch aria-hidden="true" />}
            <span className="pt-found-name">
              <b>{r.full_name}</b>
              <i>{r.default_branch}</i>
            </span>
            <button
              type="button"
              className="cx-ghost pt-small"
              disabled={busy !== null || attached.has(r.full_name) || r.archived}
              onClick={() => onPick(r)}
            >
              {attached.has(r.full_name) ? t('partners.docs.attached') : t('partners.docs.attach')}
            </button>
          </li>
        ))}
      </ul>
      <p className="muted">{t('partners.docs.repoNote')}</p>
    </div>
  );
}
