// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The logo of each messaging channel on "Kênh nhắn tin" (M12 D2-19, owner 03/12: logos of the
// tools themselves, as ma_nguon-mau shows). Path data from Simple Icons (CC0-1.0, see
// THIRD_PARTY_NOTICES.md), drawn in each brand's own colour. Zalo (Trung 19/12, v0.1.19): the
// current official Zalo logo (blue crescent chat bubble with the "Zalo" wordmark), traced from
// the image Trung supplied into one vector path, replacing the earlier home-drawn tile. The
// three Zalo tabs share it; the tab name tells them apart. Decorative: the name says the same.
import { MessageCircle } from 'lucide-react';
import { useId } from 'react';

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

// Traced from the supplied logo: viewBox 310x320, even-odd fill, vertical blue gradient.
const ZALO_PATH =
  'M120.0,318.4C66.3,312.3 28.0,284.2 10.2,238.0C2.1,216.9 0.5,202.7 0.5,153.0C0.5,96.4 2.9,81.5 16.1,54.6C26.8,32.8 50.2,9.5 69.8,1.3C74.2,-0.5 73.8,0.5 67.9,7.0C20.0,59.7 15.4,166.2 58.4,229.8C64.7,239.2 65.7,246.1 62.0,256.3C59.8,262.5 54.3,271.7 51.5,274.0C49.0,276.1 49.8,276.8 54.8,277.2C65.3,278.1 82.3,275.2 94.6,270.3L100.8,267.9L107.6,271.3C122.3,278.7 141.3,284.6 163.5,288.6C178.1,291.3 226.0,291.3 240.5,288.7C266.5,283.9 292.1,275.3 304.2,267.3C310.6,263.0 310.6,265.2 304.1,273.0C282.4,299.3 254.0,313.6 213.8,318.5C197.7,320.4 137.2,320.4 120.0,318.4ZM70.0,176.7C70.0,171.1 70.7,170.1 95.0,140.0C105.7,126.7 114.6,115.5 114.8,115.0C115.0,114.4 106.2,113.9 93.8,113.8L72.5,113.5L72.5,106.2C72.5,102.3 72.8,99.0 73.2,99.0C73.7,99.0 88.4,99.0 106.0,99.0L138.0,99.0L138.0,102.8C138.0,107.8 136.7,109.7 113.0,139.4C101.7,153.5 92.3,165.6 92.1,166.1C91.9,166.7 99.6,167.1 113.6,167.0C125.7,166.9 136.1,166.9 136.8,166.9C137.6,167.0 138.0,168.8 138.0,172.3C138.0,181.3 139.4,181.0 102.2,181.0L70.0,181.0L70.0,176.7ZM160.3,178.9C135.0,169.2 134.0,132.0 158.7,119.8C165.1,116.7 180.4,116.5 186.2,119.4C189.6,121.0 190.1,121.1 191.5,119.6C192.6,118.5 195.0,118.0 199.1,118.0L205.0,118.0L205.0,149.5L205.0,181.0L200.0,181.0C196.3,181.0 194.5,180.5 193.0,179.0C190.5,176.5 190.2,176.5 184.9,179.0C178.9,181.7 167.4,181.6 160.3,178.9ZM216.9,179.3C215.8,178.0 215.5,170.2 215.5,138.1L215.5,98.5L222.5,98.8C226.3,99.0 229.9,99.4 230.3,99.7C231.2,100.2 231.2,172.4 230.3,177.8C229.8,181.0 229.7,181.0 224.0,181.0C219.9,181.0 217.9,180.5 216.9,179.3ZM260.5,179.7C243.4,172.8 235.3,155.8 240.5,138.2C247.0,116.4 276.1,109.1 293.2,124.9C309.6,139.9 306.1,167.2 286.6,177.4C279.8,180.9 266.4,182.1 260.5,179.7ZM182.8,163.8C193.0,157.0 193.0,141.0 182.8,134.2C170.7,126.2 155.0,134.6 155.0,149.0C155.0,163.4 170.7,171.8 182.8,163.8ZM278.9,165.2C288.6,160.3 291.9,147.2 285.7,138.2C277.4,126.3 258.6,129.5 254.0,143.6C249.2,157.9 265.5,172.1 278.9,165.2Z';

function ZaloTile({ className }: { className?: string }) {
  const gradient = `zalo-g-${useId().replace(/:/g, '')}`;
  return (
    <svg
      viewBox="0 0 310 320"
      aria-hidden="true"
      focusable="false"
      className={`ch-logo ch-logo-zalo ${className ?? ''}`.trim()}
    >
      <defs>
        <linearGradient id={gradient} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#0A6CFF" />
          <stop offset="1" stopColor="#0058D8" />
        </linearGradient>
      </defs>
      <path fill={`url(#${gradient})`} fillRule="evenodd" d={ZALO_PATH} />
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
