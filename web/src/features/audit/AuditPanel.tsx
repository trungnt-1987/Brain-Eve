// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The security-audit skill's panel (v0.0.3 2F): opened from the skill's row on the Kỹ năng page
// (owner only). Upload the code to audit as a .zip (a workspace outside the Brain, deleted by
// itself after a few days), see the shared sandbox's state, delete a workspace, or start the
// audit: that opens the chat with "/security-audit ..." written, and the owner presses Send.
// ma_nguon-mau has no such panel: its audit reads a repository already on the computer.
import { FileArchive, Play, ShieldCheck, Trash2, Upload, X } from 'lucide-react';
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';

import { formatSize } from '../../brains/format';
import { formatDate } from '../../ui/datetime';
import { PhoneWarn } from '../../ui/phoneKit';
import { usePhone } from '../../ui/usePhone';
import { useDialogKeys } from '../learning/dialog';
import { ModelSelect, useProviders } from '../models/ModelSelect';
import {
  type AuditWorkspace,
  type AuditWorkspaces,
  deleteWorkspace,
  listWorkspaces,
  saveDelegateModel,
  sandboxStatus,
  type SandboxStatus,
  uploadWorkspace,
} from './api';
import './audit.css';
import './i18n';

/** The skill whose row carries the panel. */
export const AUDIT_SKILL = 'security-audit';

function message(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

/** One line on the shared sandbox: ready (with versions) or why it is not. */
export function SandboxLine({ status }: { status: SandboxStatus | null | undefined }) {
  const { t } = useTranslation();
  const phone = usePhone();
  if (phone) {
    // Phone (v0.1.29): one line, and only when something is wrong.
    if (!status || status.ok) return null;
    return <PhoneWarn text={t('sandbox.downShort')}>{t('sandbox.down', { detail: status.detail || '?' })}</PhoneWarn>;
  }
  if (status === undefined) return <p className="muted sbx-line">{t('sandbox.checking')}</p>;
  if (status === null) return null;
  if (!status.ok) {
    return (
      <p className="sbx-line sbx-down" role="status">
        {t('sandbox.down', { detail: status.detail || '?' })}
      </p>
    );
  }
  return (
    <p className="sbx-line sbx-ok" role="status">
      {t('sandbox.ready', { python: status.python || '?', node: status.node || '?', slots: status.slots })}
      {status.busy > 0 && <> {t('sandbox.busy', { busy: status.busy, slots: status.slots })}</>}
    </p>
  );
}

/** The sandbox's state, fetched once; null when this account may not see it. */
export function useSandboxStatus(): SandboxStatus | null | undefined {
  const [status, setStatus] = useState<SandboxStatus | null | undefined>(undefined);
  useEffect(() => {
    let active = true;
    sandboxStatus().then(
      (s) => active && setStatus(s),
      () => active && setStatus(null),
    );
    return () => {
      active = false;
    };
  }, []);
  return status;
}

export function AuditPanel({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const titleId = useId();
  const box = useRef<HTMLDivElement>(null);
  const first = useRef<HTMLButtonElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  useDialogKeys(box, first, onClose);
  const sandbox = useSandboxStatus();
  const [list, setList] = useState<AuditWorkspaces | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const providers = useProviders();

  const load = useCallback(async () => {
    try {
      setList(await listWorkspaces());
    } catch (err) {
      setError(t('audit.loadFailed', { message: message(err) }));
    }
  }, [t]);

  useEffect(() => {
    let live = true;
    listWorkspaces()
      .then((rows) => live && setList(rows))
      .catch((err: unknown) => live && setError(t('audit.loadFailed', { message: message(err) })));
    return () => {
      live = false;
    };
  }, [t]);

  async function pick(file: File) {
    setError(null);
    if (!file.name.toLowerCase().endsWith('.zip')) {
      setError(t('audit.notZip'));
      return;
    }
    if (list && file.size > list.max_upload_bytes) {
      setError(t('audit.tooBig', { size: formatSize(list.max_upload_bytes) }));
      return;
    }
    setUploading(true);
    setNotice(null);
    try {
      const made = await uploadWorkspace(file);
      if (made.removed.length > 0) {
        setNotice(t('audit.removed', { max: list?.max_workspaces ?? 5, names: made.removed.join(', ') }));
      }
      await load();
    } catch (err) {
      setError(t('audit.uploadFailed', { message: message(err) }));
    } finally {
      setUploading(false);
    }
  }

  async function remove(ws: AuditWorkspace) {
    setBusy(ws.id);
    setError(null);
    try {
      await deleteWorkspace(ws.id);
      await load();
    } catch (err) {
      setError(t('audit.deleteFailed', { message: message(err) }));
    } finally {
      setBusy(null);
    }
  }

  async function pickModel(provider: string, model: string) {
    setError(null);
    try {
      const saved = await saveDelegateModel({ provider: provider || null, model: model || null });
      setList((now) => (now ? { ...now, delegate: saved } : now));
    } catch (err) {
      setError(t('audit.modelFailed', { message: message(err) }));
    }
  }

  function start(ws: AuditWorkspace) {
    onClose();
    void navigate('/chat', { state: { draft: t('audit.startDraft', { name: ws.name, id: ws.id }) } });
  }

  return createPortal(
    <div className="key-scrim" onPointerDown={(e) => e.target === e.currentTarget && onClose()}>
      <div
        className="key-dialog sk-dialog audit-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        ref={box}
        tabIndex={-1}
      >
        <div className="key-dialog-head">
          <h2 id={titleId}>
            <ShieldCheck aria-hidden="true" />
            {t('audit.title')}
          </h2>
          <button type="button" className="ibtn" onClick={onClose} aria-label={t('audit.close')}>
            <X aria-hidden="true" />
          </button>
        </div>
        <div className="key-dialog-body sk-dialog-body">
          <p className="muted">
            {t('audit.lead', { days: list?.keep_days ?? 7, max: list?.max_workspaces ?? 5 })}
          </p>
          <SandboxLine status={sandbox} />
          <div className="audit-upload">
            <button
              type="button"
              ref={first}
              disabled={uploading || list === null}
              onClick={() => picker.current?.click()}
            >
              <Upload aria-hidden="true" />
              {uploading ? t('audit.uploading') : t('audit.upload')}
            </button>
            {list && <span className="muted">{t('audit.limit', { size: formatSize(list.max_upload_bytes) })}</span>}
            <input
              ref={picker}
              type="file"
              accept=".zip,application/zip"
              hidden
              data-testid="audit-file"
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = '';
                if (file) void pick(file);
              }}
            />
          </div>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          {notice && (
            <p className="muted" role="status">
              {notice}
            </p>
          )}
          {list && list.workspaces.length === 0 && <p className="muted">{t('audit.empty')}</p>}
          {list && list.workspaces.length > 0 && (
            <ul className="audit-list">
              {list.workspaces.map((ws) => (
                <li key={ws.id}>
                  <FileArchive aria-hidden="true" />
                  <div className="audit-main">
                    <b>{ws.name}</b>
                    <span className="muted">
                      {t('audit.files', { count: ws.files, size: formatSize(ws.bytes) })} ·{' '}
                      {t('audit.expires', { when: formatDate(new Date(ws.expires * 1000)) })}
                    </span>
                  </div>
                  <button
                    type="button"
                    className="primary"
                    disabled={sandbox === null || sandbox?.ok === false}
                    aria-label={t('audit.startNamed', { name: ws.name })}
                    onClick={() => start(ws)}
                  >
                    <Play aria-hidden="true" />
                    {t('audit.start')}
                  </button>
                  <button
                    type="button"
                    className="ibtn"
                    disabled={busy === ws.id}
                    title={t('audit.delete')}
                    aria-label={t('audit.deleteNamed', { name: ws.name })}
                    onClick={() => void remove(ws)}
                  >
                    <Trash2 aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          )}
          {list && (
            <div className="audit-model">
              <label htmlFor="audit-model">{t('audit.model')}</label>
              <ModelSelect
                id="audit-model"
                providers={providers}
                provider={list.delegate.provider ?? ''}
                model={list.delegate.model ?? ''}
                emptyLabel={t('audit.modelOrder')}
                onChange={(p, m) => void pickModel(p, m)}
              />
              <p className="muted">{t('audit.modelHint')}</p>
            </div>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
