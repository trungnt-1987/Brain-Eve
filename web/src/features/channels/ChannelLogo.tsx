// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The logo of each messaging channel on "Kênh nhắn tin" (M12 D2-19, owner 03/12: logos of the
// tools themselves, as ma_nguon-mau shows). Path data from Simple Icons (CC0-1.0, see
// THIRD_PARTY_NOTICES.md), drawn in each brand's own colour. The three Zalo tabs share Zalo's
// logo; the tab name tells them apart. Decorative: the name next to it says the same.
import { MessageCircle } from 'lucide-react';

import { LOGO_PATHS } from '../models/logos';

const BRANDS: Record<string, { key: string; color: string }> = {
  telegram: { key: 'telegram', color: '#26A5E4' },
  whatsapp: { key: 'whatsapp', color: '#25D366' },
  messenger: { key: 'messenger', color: '#0866FF' },
  zalo_bot: { key: 'zalo', color: '#0068FF' },
  zalo_oa: { key: 'zalo', color: '#0068FF' },
  zalo_personal: { key: 'zalo', color: '#0068FF' },
};

export function ChannelLogo({ id, className }: { id: string; className?: string }) {
  const brand = BRANDS[id];
  const path = brand ? LOGO_PATHS[brand.key] : undefined;
  if (!brand || !path) return <MessageCircle aria-hidden="true" className={className} />;
  return (
    <svg viewBox="0 0 24 24" fill={brand.color} aria-hidden="true" focusable="false" className={`ch-logo ch-logo-${brand.key} ${className ?? ''}`.trim()}>
      <path d={path.d} />
    </svg>
  );
}
