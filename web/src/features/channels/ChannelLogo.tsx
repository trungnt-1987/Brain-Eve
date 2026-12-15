// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The logo of each messaging channel on "Kênh nhắn tin" (M12 D2-19, owner 03/12: logos of the
// tools themselves, as ma_nguon-mau shows). Path data from Simple Icons (CC0-1.0, see
// THIRD_PARTY_NOTICES.md), drawn in each brand's own colour. Zalo (Trung 03/12: another icon
// than the wordmark): a blue app tile with a white chat bubble and a "Z", drawn for Eve. The
// three Zalo tabs share it; the tab name tells them apart. Decorative: the name says the same.
import { MessageCircle } from 'lucide-react';

import { LOGO_PATHS } from '../models/logos';

const BRANDS: Record<string, { key: string; color: string }> = {
  telegram: { key: 'telegram', color: '#26A5E4' },
  whatsapp: { key: 'whatsapp', color: '#25D366' },
  messenger: { key: 'messenger', color: '#0866FF' },
  facebook: { key: 'facebook', color: '#0866FF' },
  zalo_bot: { key: 'zalo', color: '#0068FF' },
  zalo_oa: { key: 'zalo', color: '#0068FF' },
  zalo_personal: { key: 'zalo', color: '#0068FF' },
};

function ZaloTile({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" className={`ch-logo ch-logo-zalo ${className ?? ''}`.trim()}>
      <rect width="24" height="24" rx="6" fill="#0068FF" />
      <path
        fill="#FFFFFF"
        d="M12 4.6c-4.6 0-8.3 3-8.3 6.8 0 2.1 1.1 4 2.9 5.2l-.5 2.6 2.9-1.5c.9.3 1.9.4 3 .4 4.6 0 8.3-3 8.3-6.8S16.6 4.6 12 4.6z"
      />
      <path d="M9.1 9.1h5.8l-5.8 4.8h5.8" fill="none" stroke="#0068FF" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function ChannelLogo({ id, className }: { id: string; className?: string }) {
  const brand = BRANDS[id];
  if (brand?.key === 'zalo') return <ZaloTile className={className} />;
  const path = brand ? LOGO_PATHS[brand.key] : undefined;
  if (!brand || !path) return <MessageCircle aria-hidden="true" className={className} />;
  return (
    <svg viewBox="0 0 24 24" fill={brand.color} aria-hidden="true" focusable="false" className={`ch-logo ch-logo-${brand.key} ${className ?? ''}`.trim()}>
      <path d={path.d} />
    </svg>
  );
}
