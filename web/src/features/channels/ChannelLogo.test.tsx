// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { ChannelLogo } from './ChannelLogo';

describe('ChannelLogo', () => {
  it('draws the same current Zalo logo for the three Zalo channels (v0.1.19)', () => {
    const paths = ['zalo_personal', 'zalo_oa', 'zalo_bot'].map((id) => {
      const { container, unmount } = render(<ChannelLogo id={id} />);
      const svg = container.querySelector('svg.ch-logo-zalo');
      expect(svg).not.toBeNull();
      // One traced vector: a single filled path with a gradient, no tile and no home-made letter.
      expect(svg?.querySelectorAll('path')).toHaveLength(1);
      expect(svg?.querySelector('rect')).toBeNull();
      const d = svg?.querySelector('path')?.getAttribute('d') ?? '';
      unmount();
      return d;
    });
    expect(new Set(paths).size).toBe(1);
    expect(paths[0]?.length).toBeGreaterThan(500);
  });

  it('keeps the other channel logos', () => {
    const { container } = render(<ChannelLogo id="telegram" />);
    expect(container.querySelector('svg.ch-logo-telegram')).not.toBeNull();
  });
});
