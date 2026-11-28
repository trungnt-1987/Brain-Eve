// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Building blocks of the Settings sections (M9.2 rows, shared by every section since PR9).
import { type ReactNode, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

export type Status = { ok: boolean; text: string } | null;

/** "Saved" for a moment after a change, or the error until the next change. */
export function useRowStatus(): [Status, (status: Status) => void] {
  const [status, setStatus] = useState<Status>(null);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const show = (next: Status) => {
    window.clearTimeout(timer.current);
    setStatus(next);
    if (next?.ok) timer.current = window.setTimeout(() => setStatus(null), 2000);
  };
  return [status, show];
}

export function Row({
  label,
  hint,
  where,
  status,
  children,
  labelId,
  extra,
}: {
  label: string;
  hint?: ReactNode;
  where: 'browser' | 'server';
  status: Status;
  children: ReactNode;
  labelId: string;
  extra?: ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <div className="set-row">
      <div className="set-label">
        <span className="set-name">
          <span id={labelId}>{label}</span>
          <span className={`set-where set-where-${where}`}>{t(`settings.where.${where}`)}</span>
        </span>
        {hint && <span className="set-hint">{hint}</span>}
      </div>
      <div className="set-control">
        {children}
        <span className={status && !status.ok ? 'set-status bad' : 'set-status'} role="status">
          {status?.text ?? ''}
        </span>
      </div>
      {extra}
    </div>
  );
}

/** Native radios drawn as one joined button bar: arrow keys and screen readers just work. */
export function Segmented<T extends string>({
  name,
  labelId,
  value,
  options,
  onChange,
}: {
  name: string;
  labelId: string;
  value: T;
  options: { value: T; label: string; icon?: ReactNode }[];
  onChange: (value: T) => void;
}) {
  return (
    <div className="seg" role="radiogroup" aria-labelledby={labelId}>
      {options.map((o) => (
        <label key={o.value} className={o.value === value ? 'seg-item on' : 'seg-item'}>
          <input
            type="radio"
            name={name}
            value={o.value}
            checked={o.value === value}
            onChange={() => onChange(o.value)}
          />
          {o.icon}
          <span>{o.label}</span>
        </label>
      ))}
    </div>
  );
}

