// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Repository GitHub" in the "+" menu (v0.4.0): pick one of the owner's repositories and let
// this chat read a snapshot of it. Nothing can be written back to GitHub.
import { GitBranch, Lock } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { Shell } from '../../chat/WorkDialogs';
import { getGitHub, type GitHubRepo, type GitHubStatus, listGitHubRepos } from './api';

export function RepoDialog({
  busy,
  failed,
  onClose,
  onPick,
}: {
  busy: boolean;
  failed: boolean;
  onClose: () => void;
  onPick: (repo: GitHubRepo, ref: string) => void;
}) {
  const { t } = useTranslation();
  const [status, setStatus] = useState<GitHubStatus | null>(null);
  const [query, setQuery] = useState('');
  const [rows, setRows] = useState<GitHubRepo[] | null>(null);
  const [problem, setProblem] = useState(false);
  const [ref, setRef] = useState('');

  useEffect(() => {
    let live = true;
    getGitHub()
      .then((answer) => live && setStatus(answer))
      .catch(() => live && setProblem(true));
    return () => {
      live = false;
    };
  }, []);

  const usable = status?.connected && status.state !== 'rejected';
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

  return (
    <Shell title={t('chat.repo.title')} icon={<GitBranch aria-hidden="true" />} onClose={onClose}>
      {problem && (
        <p className="error" role="alert">
          {t('chat.repo.listFailed')}
        </p>
      )}
      {failed && (
        <p className="error" role="alert">
          {t('chat.repo.failed')}
        </p>
      )}
      {status && !usable && (
        <p className="muted">
          {t(status.connected ? 'chat.repo.rejected' : 'chat.repo.notConnected')}{' '}
          <Link to="/connections" onClick={onClose}>
            {t('chat.repo.openConnections')}
          </Link>
        </p>
      )}
      {usable && (
        <>
          <label className="cx-work-roots">
            <span>{t('chat.repo.search')}</span>
            <input type="search" value={query} maxLength={100} onChange={(e) => setQuery(e.target.value)} />
          </label>
          <label className="cx-work-roots">
            <span>{t('chat.repo.branch')}</span>
            <input value={ref} maxLength={100} placeholder={t('chat.repo.branchHint')} onChange={(e) => setRef(e.target.value)} />
          </label>
          <p className="muted">{t('chat.repo.privacy')}</p>
          {busy && (
            <p className="muted" role="status">
              {t('chat.repo.reading')}
            </p>
          )}
          {rows === null && !problem && (
            <p className="muted" role="status">
              {t('common.loading')}
            </p>
          )}
          {rows?.length === 0 && <p className="muted">{t('chat.repo.none')}</p>}
          <ul className="cx-note-list">
            {(rows ?? []).map((repo) => (
              <li key={repo.full_name}>
                <button type="button" disabled={busy} onClick={() => onPick(repo, ref.trim())}>
                  {repo.private ? <Lock aria-hidden="true" /> : <GitBranch aria-hidden="true" />}
                  <span>
                    <b>{repo.full_name}</b>
                    <small>{repo.private ? t('chat.repo.private') : t('chat.repo.public')}</small>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </Shell>
  );
}
