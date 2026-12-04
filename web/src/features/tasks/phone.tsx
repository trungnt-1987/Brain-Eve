// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Nhiệm vụ on a phone (04/12, laid out like ma_nguon-mau): the two tabs as one switch, then a
// card of lists (Tất cả, Hôm nay, ...) one per row with its count and a chevron; a row opens
// that list alone under a bar with a back button. The chosen list lives in the address
// (?list=...), so the phone's own back gesture goes back to the lists.
import { ChevronLeft, ChevronRight, type LucideIcon } from 'lucide-react';
import { type ReactNode, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

/** Same width as the shell's drawer and bottom bar. */
export const PHONE_QUERY = '(max-width: 720px)';

export function usePhone(): boolean {
  const query = () => typeof window.matchMedia === 'function' && window.matchMedia(PHONE_QUERY).matches;
  const [phone, setPhone] = useState(query);
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return undefined;
    const list = window.matchMedia(PHONE_QUERY);
    const onChange = () => setPhone(list.matches);
    list.addEventListener?.('change', onChange);
    return () => list.removeEventListener?.('change', onChange);
  }, []);
  return phone;
}

export function PhoneRow({
  icon: Icon,
  tone,
  label,
  count,
  onOpen,
  mark,
}: {
  icon?: LucideIcon;
  tone?: string;
  label: string;
  count?: number | null;
  onOpen: () => void;
  mark?: ReactNode;
}) {
  return (
    <button type="button" className="tk-pl" onClick={onOpen}>
      {mark ?? (Icon && <Icon aria-hidden="true" className={tone ? `tk-pl-ic tk-tone-${tone}` : 'tk-pl-ic'} />)}
      <span className="tk-pl-lbl">{label}</span>
      {count ? <span className="tk-pl-n">{count}</span> : null}
      <ChevronRight aria-hidden="true" className="tk-pl-chev" />
    </button>
  );
}

export function PhoneBar({ title, onBack }: { title: string; onBack: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="tk-pbar">
      <button type="button" className="tk-pback" aria-label={t('tasks.phone.back')} onClick={onBack}>
        <ChevronLeft aria-hidden="true" />
      </button>
      <h2 className="tk-ptitle">{title}</h2>
      <span />
    </div>
  );
}
