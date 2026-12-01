// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Giới thiệu list must name every runtime dependency with the license it ships under.
import { describe, expect, it } from 'vitest';

import pkg from '../../../package.json';
import { WEB_PACKAGES } from './thirdParty';

// Each installed package's own manifest, read at test time (Vite resolves the glob).
const manifests = import.meta.glob<{ name: string; license?: string }>('/node_modules/{*,@*/*}/package.json', {
  eager: true,
  import: 'default',
});
const byName = new Map(Object.values(manifests).map((m) => [m.name, m]));

describe('third-party list', () => {
  it('names every dependency of package.json', () => {
    const listed = new Set(WEB_PACKAGES.map((w) => w.name));
    for (const name of Object.keys(pkg.dependencies)) expect(listed, name).toContain(name);
  });

  it('gives the license each package declares', () => {
    for (const work of WEB_PACKAGES) expect(byName.get(work.name)?.license, work.name).toBe(work.license);
  });
});
