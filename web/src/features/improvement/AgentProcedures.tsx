// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Quy trình đã duyệt" of one assistant (v0.0.3 Đợt 5, 5H, M5-M7, like ma_nguon-mau's agent
// procedure overlay): drafts, applying on chosen surfaces after the owner read it, revert,
// bundles in use, and offering a procedure to another assistant (untested there).
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import * as api from './api';
import './i18n';
import './improvement.css';
import { NoteLine, PointerLine, useAct } from './VerifiedDialog';
import { useKept } from '../../ui/useKept';

const SURFACES = ['dm', 'team', 'workflow'] as const;

export function AgentProcedures({ slug, others }: { slug: string; others: { slug: string; name: string }[] }) {
  const { t } = useTranslation();
  const [data, setData] = useState<{ procedures: api.Procedure[]; overlays: api.Pointer[]; bundles: api.Pointer[] } | null>(null);
  const [text, setText] = useKept(`agent.${slug}.procedure`, '');
  const [version, setVersion] = useState(0);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const { busy, note, act } = useAct(reload, `agent.${slug}.procedure.note`);

  useEffect(() => {
    let live = true;
    api
      .listProcedures(slug)
      .then((x) => live && setData(x))
      .catch(() => live && setData(null));
    return () => {
      live = false;
    };
  }, [slug, version]);

  const inUse = new Set((data?.overlays ?? []).filter((p) => p.state === 'active').map((p) => p.ref_id));
  return (
    <section aria-labelledby="pt-procedure" className="imp-section">
      <h3 id="pt-procedure">{t('imp.proc.title')}</h3>
      <p className="muted">{t('imp.proc.hint')}</p>
      <ul className="imp-list">
        {(data?.overlays ?? [])
          .filter((p) => !p.bundle_id)
          .map((p) => (
            <li key={p.pointer_id}>
              <PointerLine p={p} busy={busy} onRevert={() => void act(() => api.revertProcedure(p), t('imp.done'))} />
              <small className="muted"> · {((p.scope.surfaces as string[] | undefined) ?? []).map((s) => t(`imp.proc.surfaces.${s}`)).join(', ')}</small>
            </li>
          ))}
      </ul>
      {(data?.bundles ?? []).length > 0 && (
        <>
          <h4>{t('imp.proc.bundles')}</h4>
          <ul className="imp-list">
            {(data?.bundles ?? []).map((p) => (
              <li key={p.pointer_id}>
                <PointerLine p={p} busy={busy} onRevert={() => void act(() => api.revertBundle(p), t('imp.done'))} />
              </li>
            ))}
          </ul>
        </>
      )}
      {data && data.procedures.length === 0 && <p className="muted">{t('imp.proc.empty')}</p>}
      <ul className="imp-list">
        {(data?.procedures ?? []).map((p) => (
          <ProcedureItem key={p.procedure_id} p={p} inUse={inUse.has(p.procedure_id)} others={others.filter((o) => o.slug !== slug)} busy={busy} act={act} />
        ))}
      </ul>
      <form
        className="imp-form"
        onSubmit={(e) => {
          e.preventDefault();
          void act(async () => {
            await api.stageProcedure(slug, text);
            setText('');
          }, t('imp.done'));
        }}
      >
        <label>
          {t('imp.proc.text')}
          <textarea rows={3} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
        </label>
        <button type="submit" className="btn" disabled={busy || text.trim().length < 10}>
          {t('imp.proc.stage')}
        </button>
      </form>
      <NoteLine note={note} />
    </section>
  );
}

function ProcedureItem({
  p,
  inUse,
  others,
  busy,
  act,
}: {
  p: api.Procedure;
  inUse: boolean;
  others: { slug: string; name: string }[];
  busy: boolean;
  act: (work: () => Promise<unknown>, done: string) => Promise<void>;
}) {
  const { t } = useTranslation();
  const [surfaces, setSurfaces] = useState<string[]>(['dm']);
  const [read, setRead] = useState(false);
  const [to, setTo] = useState('');
  return (
    <li>
      <small className="muted">
        {t(`imp.proc.source.${p.source}`, { defaultValue: p.source })} · {t(`imp.proc.status.${p.status}`, { defaultValue: p.status })} · {p.created_at.slice(0, 10)}
      </small>
      <pre className="imp-text imp-text-small">{p.text}</pre>
      {!inUse && (
        <div className="imp-row">
          {SURFACES.map((s) => (
            <label key={s} className="imp-check">
              <input
                type="checkbox"
                checked={surfaces.includes(s)}
                onChange={(e) => setSurfaces(e.target.checked ? [...surfaces, s] : surfaces.filter((x) => x !== s))}
              />
              {t(`imp.proc.surfaces.${s}`)}
            </label>
          ))}
          <label className="imp-check">
            <input type="checkbox" checked={read} onChange={(e) => setRead(e.target.checked)} />
            {t('imp.proc.confirm')}
          </label>
          <button type="button" className="btn imp-small" disabled={busy || !read || surfaces.length === 0} onClick={() => void act(() => api.applyProcedure(p.procedure_id, surfaces), t('imp.done'))}>
            {t('imp.proc.apply')}
          </button>
        </div>
      )}
      {others.length > 0 && (
        <div className="imp-row">
          <select aria-label={t('imp.proc.transfer')} value={to} onChange={(e) => setTo(e.target.value)}>
            <option value="">{t('imp.proc.transfer')}</option>
            {others.map((o) => (
              <option key={o.slug} value={o.slug}>
                {o.name}
              </option>
            ))}
          </select>
          <button type="button" className="btn imp-small" disabled={busy || !to} onClick={() => void act(() => api.transfer(p.procedure_id, 'agent', to), t('imp.done'))}>
            {t('imp.proc.transfer')}
          </button>
        </div>
      )}
    </li>
  );
}
