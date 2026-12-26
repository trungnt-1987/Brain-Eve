// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The history of a note that is gone (QA2-14): "Xem lịch sử" beside "Ghi chú này không còn". One
// press brings back what the deletion took; an older version can be read and restored too.
import { History } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { type HistoryEntry, type Note, noteHistory, noteVersion, revertCommit, saveNote } from '../brainApi';
import { Markdown } from '../chat/Markdown';
import { SheetDialog } from '../features/learning/SheetDialog';
import { formatDateTime } from '../ui/datetime';
import { actorOf, kindOf } from './history';

/** The commit that deleted this note alone or the skill it belongs to: undoing it brings back
 * nothing else. A larger folder deletion is left to the versions below. */
export function deletionOf(path: string, entry: HistoryEntry | undefined): string | null {
  const target = /^eve: delete (.+) \([^()]*\)\s*$/.exec(entry?.message ?? '')?.[1];
  const skill = /^skills\/[^/]+\//.exec(path)?.[0];
  return entry && (target === path || (skill !== undefined && target === skill)) ? entry.sha : null;
}

interface Props {
  path: string;
  /** The note is there again. */
  onRestored: () => void;
  onClose: () => void;
}

export function DeletedNote({ path, onRestored, onClose }: Props) {
  const { t } = useTranslation();
  const [history, setHistory] = useState<HistoryEntry[] | null>(null);
  const [version, setVersion] = useState<{ entry: HistoryEntry; note: Note } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    noteHistory(path).then(
      (rows) => live && setHistory(rows),
      () => live && setProblem(t('sb.history.loadFailed')),
    );
    return () => {
      live = false;
    };
  }, [path, t]);

  async function act(work: () => Promise<unknown>, failed: string, done?: () => void) {
    setProblem(null);
    setBusy(true);
    try {
      await work();
      done?.();
    } catch {
      setProblem(failed);
    } finally {
      setBusy(false);
    }
  }

  const deletion = deletionOf(path, history?.[0]);
  const versions = history?.filter((entry) => kindOf(entry.message) !== 'delete') ?? [];
  const restoreVersion = ({ entry, note }: { entry: HistoryEntry; note: Note }) =>
    act(
      () => saveNote(path, note.body, note.frontmatter, null, { restoredFrom: entry.sha, create: true }),
      t('sb.history.restoreFailed'),
      onRestored,
    );

  return (
    <SheetDialog title={t('sb.history.gone')} icon={History} onClose={onClose} closeLabel={t('sb.history.close')} box="sb-gone" body="sb-gone-body">
      <p className="sb-meta">{path}</p>
      {problem && (
        <p className="sb-problem" role="alert">
          {problem}
        </p>
      )}
      {version ? (
        <>
          <p className="sb-meta">{t('sb.history.versionOf', { date: formatDateTime(version.entry.date) })}</p>
          <div className="sb-actions">
            <button type="button" disabled={busy} onClick={() => void restoreVersion(version)}>
              {t('sb.history.restore')}
            </button>
            <button type="button" className="secondary" onClick={() => setVersion(null)}>
              {t('sb.history.back')}
            </button>
          </div>
          <div className="sb-version">
            <Markdown text={version.note.body} />
          </div>
        </>
      ) : (
        <>
          {deletion && (
            <div className="sb-actions">
              <button type="button" disabled={busy} onClick={() => void act(() => revertCommit(deletion), t('sb.history.restoreFailed'), onRestored)}>
                {t('sb.history.restoreDeleted')}
              </button>
            </div>
          )}
          {!history && !problem && <p className="sb-meta">{t('common.loading')}</p>}
          <ol className="sb-history-list">
            {versions.map((entry) => (
              <li key={entry.sha}>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    void act(async () => setVersion({ entry, note: await noteVersion(path, entry.sha) }), t('sb.history.versionFailed'))
                  }
                >
                  <span>{t(`sb.history.kind.${kindOf(entry.message)}`)}</span>
                  <small>
                    {formatDateTime(entry.date)} · {actorOf(entry.message) ?? t('sb.history.byEve')}
                  </small>
                </button>
              </li>
            ))}
            {history && versions.length === 0 && <li className="sb-meta">{t('sb.history.empty')}</li>}
          </ol>
        </>
      )}
    </SheetDialog>
  );
}
