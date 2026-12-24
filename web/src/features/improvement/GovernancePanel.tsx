// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Tự học > Cải tiến (v0.0.3 Đợt 5, 5H, M0 + M8, like ma_nguon-mau's improvement governance):
// the policy switch, what is applied now and "pause everything", what to improve first, and
// exporting or importing reviewed procedures.
import { confirm } from '../../ui/confirm';
import type { TFunction } from 'i18next';
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { PageNote } from '../../shell/phone/PhoneBar';
import { PhoneFold, PhoneSelect } from '../../ui/phoneKit';
import { Said } from '../../ui/Sheet';
import { useKept } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { listAgents } from '../partners/api';
import * as api from './api';
import './i18n';
import './improvement.css';
import { NoteLine, PointerLine, useAct } from './VerifiedDialog';

/** A need by the name the owner knows: "Thử nghiệm: <tiêu đề>", "Kỹ năng: <tên>" (QA4-011). */
function needName(need: api.Need, t: TFunction): string {
  const [kind = '', ...rest] = need.family.split(':');
  const name = need.label || rest.join(':') || need.family;
  return ['experiment', 'skill', 'agent', 'workflow'].includes(kind) ? `${t(`imp.gov.needKind.${kind}`)}: ${name}` : name;
}

export function GovernancePanel() {
  const { t } = useTranslation();
  const phone = usePhone();
  const [gov, setGov] = useState<api.Governance | null>(null);
  const [needs, setNeeds] = useState<api.Need[]>([]);
  const [procs, setProcs] = useState<api.Procedure[]>([]);
  const [imports, setImports] = useState<api.Procedure[]>([]);
  const [picked, setPicked] = useKept<string[]>('imp.gov.picked', []);
  const [names, setNames] = useState<Record<string, string>>({});
  const [version, setVersion] = useState(0);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const { busy, note, setNote, act } = useAct(reload, 'imp.gov.note');

  useEffect(() => {
    let live = true;
    // The assistants' names, for the list of procedures (their slugs are internal codes).
    listAgents()
      .then((a) => live && setNames(Object.fromEntries(a.agents.map((x) => [x.slug, x.name]))))
      .catch(() => undefined);
    Promise.all([api.getGovernance(), api.getNeeds(), api.listProcedures(), api.listImports()])
      .then(([g, n, p, i]) => {
        if (!live) return;
        setGov(g);
        setNeeds(n);
        setProcs(p.procedures);
        setImports(i);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [version]);

  async function download() {
    const out = await api.exportPackage(picked);
    const blob = new Blob([JSON.stringify(out.package, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'eve-quy-trinh.json';
    a.click();
    URL.revokeObjectURL(url);
  }

  async function upload(file: File) {
    let pkg: unknown;
    try {
      pkg = JSON.parse(await file.text());
    } catch (err) {
      setNote({ ok: false, text: String(err) });
      return;
    }
    await act(async () => {
      const out = await api.importPackage(pkg as Record<string, unknown>);
      const staged = out.items.filter((x) => x.result === 'staged').length;
      setNote({ ok: true, text: t('imp.gov.imported', { staged, skipped: out.items.length - staged }) });
    }, t('imp.done'));
  }

  const policy = gov?.policy;
  const applied = (
    <>
      <ul className="imp-list">
        {(gov?.live ?? []).map((p) => (
          <li key={p.pointer_id}>
            <small className="muted">{p.kind} · </small>
            <PointerLine p={p} busy={busy} />
          </li>
        ))}
      </ul>
      <button
        type="button"
        className="btn"
        disabled={busy || (gov?.count ?? 0) + (gov?.grants ?? 0) === 0}
        onClick={() =>
          void confirm({ body: t('imp.gov.suspendConfirm'), confirmLabel: t('imp.gov.suspendAll'), tone: 'danger' }).then((ok) => {
            if (!ok) return;
            void act(async () => {
              const out = await api.suspendAll();
              setNote({ ok: true, text: t('imp.gov.suspended', { count: out.suspended }) });
            }, t('imp.done'));
          })
        }
      >
        {t('imp.gov.suspendAll')}
      </button>
    </>
  );
  const first = (
    <>
      {needs.length === 0 && <p className="muted">{t('imp.gov.needsEmpty')}</p>}
      <ol className="imp-list">
        {needs.slice(0, 10).map((n) => (
          <li key={n.family}>
            {needName(n, t)} <small className="muted">· {t('imp.gov.needScore', { score: Math.round(n.score) })}</small>
          </li>
        ))}
      </ol>
    </>
  );
  const packages = (
    <>
      <p className="muted">{t('imp.gov.exportHint')}</p>
      <ul className="imp-list">
        {procs.map((p) => (
          <li key={p.procedure_id}>
            <label className="imp-check">
              <input
                type="checkbox"
                checked={picked.includes(p.procedure_id)}
                onChange={(e) => setPicked(e.target.checked ? [...picked, p.procedure_id] : picked.filter((x) => x !== p.procedure_id))}
              />
              {names[p.agent_slug] ?? p.agent_slug}: {p.text.slice(0, 80)}
            </label>
          </li>
        ))}
      </ul>
      <button type="button" className="btn" disabled={busy || picked.length === 0} onClick={() => void act(download, t('imp.done'))}>
        {t('imp.gov.export')}
      </button>
      <label className="btn imp-file">
        {t('imp.gov.import')}
        <input
          type="file"
          accept="application/json,.json"
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = '';
            if (file) void upload(file);
          }}
        />
      </label>
      {imports.length > 0 && (
        <>
          <h4>{t('imp.gov.imports')}</h4>
          <ul className="imp-list">
            {imports.map((p) => (
              <li key={p.procedure_id}>
                {p.agent_slug} · {t(`imp.proc.status.${p.status}`, { defaultValue: p.status })} · {p.created_at.slice(0, 10)}
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );

  if (phone) {
    return (
      <>
        <PageNote text={t('imp.gov.caps')}>{null}</PageNote>
        <Said>
          <NoteLine note={note} />
        </Said>
        <ul className="ph-list">
          {policy && (
            <PhoneSelect
              title={t('imp.gov.policy')}
              value={policy.mode === 'off' ? 'off' : 'suggest'}
              disabled={busy}
              note={t('imp.gov.caps')}
              onChange={(mode) => void act(() => api.setPolicy(mode, policy.version), t('imp.done'))}
              options={[
                { value: 'suggest', label: t('imp.phone.on'), sub: t('imp.phone.onHint') },
                { value: 'off', label: t('imp.gov.off') },
              ]}
            />
          )}
          <PhoneFold title={t('imp.phone.live')} value={gov?.count ?? 0}>
            <div className="sheet-text imp-sheet">{applied}</div>
          </PhoneFold>
          <PhoneFold title={t('imp.gov.needs')} value={needs.length}>
            <div className="sheet-text imp-sheet">{first}</div>
          </PhoneFold>
          <PhoneFold title={t('imp.phone.packages')}>
            <div className="sheet-text imp-sheet">{packages}</div>
          </PhoneFold>
        </ul>
      </>
    );
  }

  return (
    <div className="imp-pane imp-gov">
      <section aria-labelledby="imp-policy">
        <h3 id="imp-policy">{t('imp.gov.policy')}</h3>
        {policy && (
          <div className="imp-row" role="radiogroup" aria-labelledby="imp-policy">
            {(['suggest', 'off'] as const).map((mode) => (
              <label key={mode} className="imp-check">
                <input
                  type="radio"
                  name="imp-mode"
                  checked={policy.mode === mode}
                  disabled={busy}
                  onChange={() => void act(() => api.setPolicy(mode, policy.version), t('imp.done'))}
                />
                {t(mode === 'off' ? 'imp.gov.off' : 'imp.gov.on')}
              </label>
            ))}
          </div>
        )}
        <p className="muted">{t('imp.gov.caps')}</p>
      </section>
      <section aria-labelledby="imp-live">
        <h3 id="imp-live">{t('imp.gov.live', { count: gov?.count ?? 0 })}</h3>
        {applied}
      </section>
      <section aria-labelledby="imp-needs">
        <h3 id="imp-needs">{t('imp.gov.needs')}</h3>
        {first}
      </section>
      <section aria-labelledby="imp-export">
        <h3 id="imp-export">{t('imp.gov.export')}</h3>
        {packages}
      </section>
      <NoteLine note={note} />
    </div>
  );
}
