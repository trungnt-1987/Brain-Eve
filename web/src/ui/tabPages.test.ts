// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { describe, expect, it } from 'vitest';

import { cutPages, HINT_PX } from './tabPages';

/** The seven tabs of a department, as wide as they are drawn. */
const TEAM = [89, 45, 83, 68, 77, 76, 76];

describe('cutPages', () => {
  it('leaves tabs that fit on one page', () => {
    expect(cutPages([90, 80, 70], 360)).toEqual([0]);
    expect(cutPages([], 360)).toEqual([0]);
  });

  it('cuts the seven tabs of Team into 4 and 3 on any phone, also where 5 would fit', () => {
    for (const room of [360, 375, 390, 412, 430]) expect(cutPages(TEAM, room)).toEqual([0, 4]);
  });

  it('puts every tab on one page only, with room for the arrows on all but the last', () => {
    for (let room = 200; room < 520; room += 10) {
      const starts = cutPages(TEAM, room);
      const pages = starts.map((from, i) => TEAM.slice(from, starts[i + 1]));
      expect(pages.flat()).toEqual(TEAM);
      pages.forEach((page, i) => {
        const width = page.reduce((a, b) => a + b, 8);
        expect(width).toBeLessThanOrEqual(i < pages.length - 1 ? room - HINT_PX : room);
      });
    }
  });

  it('gives a tab wider than the phone a page of its own', () => {
    expect(cutPages([500, 60, 60], 320)).toEqual([0, 1]);
    expect(cutPages([60, 500], 320)).toEqual([0, 1]);
  });
});
