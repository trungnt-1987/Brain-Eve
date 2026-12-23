// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Test doubles of the phone layout (v0.1.29): jsdom has no width, so a test says it is a phone, and a
// page drawn without the shell gets the top bar it hands its buttons to.
import type { ReactNode } from 'react';
import { vi } from 'vitest';

import { BrainsValueProvider } from './brains/BrainsContext';
import { PhoneBarProvider } from './shell/phone/PhoneBar';
import { BRAIN } from './test-utils';

const WIDTH = 390;

function matches(query: string): boolean {
  const max = /max-width:\s*(\d+)px/.exec(query);
  const min = /min-width:\s*(\d+)px/.exec(query);
  if (!max && !min) return query.includes('pointer: coarse') || query.includes('hover: none');
  return (!max || WIDTH <= Number(max[1])) && (!min || WIDTH >= Number(min[1]));
}

/** From here on the window is a phone; ``vi.unstubAllGlobals()`` puts it back. */
export function asPhone(): void {
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: matches(query),
    media: query,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

/** The top bar over one screen, as the shell draws them. */
export function PhoneScreen({ title = 'Eve', help, children }: { title?: string; help?: string; children: ReactNode }) {
  return (
    <BrainsValueProvider value={{ current: BRAIN, brains: [BRAIN], maxBrains: 10, reload: () => Promise.resolve() }}>
      <PhoneBarProvider title={title} help={help}>
        {(bar) => (
          <>
            <header>{bar}</header>
            <main>{children}</main>
          </>
        )}
      </PhoneBarProvider>
    </BrainsValueProvider>
  );
}
