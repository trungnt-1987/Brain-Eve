// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { describe, expect, it, vi } from 'vitest';

import { drawLabels, type GraphColors, isDarkColor, toRgb } from './graphStyle';
import {
  apply,
  arc,
  CAM,
  columns,
  decoration,
  frontAngles,
  KIND,
  logoPoints,
  seedOf,
  outlineLight,
  outlineRadius,
  project,
  rotation,
  scaleFor,
  seeded,
  toSphere,
  type Vec3,
} from './sphere';

const len = (v: ArrayLike<number>) => Math.hypot(v[0] ?? 0, v[1] ?? 0, v[2] ?? 0);

describe('notes on the sphere', () => {
  it('puts the middle of the picture in front and keeps every note on the sphere', () => {
    const ids = ['mid', 'east', 'south', 'far'];
    const pos = new Map([
      ['mid', { x: 0, y: 0 }],
      ['east', { x: 100, y: 0 }],
      ['south', { x: 0, y: 100 }],
      ['far', { x: -60, y: -60 }],
    ]);
    const out = toSphere(ids, pos);
    for (let i = 0; i < ids.length; i++) expect(len(out.subarray(i * 3, i * 3 + 3))).toBeCloseTo(1, 5);
    // "mid" is near the centre of mass, so near the front pole (z = -1).
    expect(out[2]).toBeLessThan(-0.85);
    // East stays to the right; south (screen y down) goes below.
    expect(out[3]).toBeGreaterThan(0);
    expect(out[7]).toBeLessThan(0);
  });

  it('copes with no positions and a single note', () => {
    expect(toSphere([], new Map())).toHaveLength(0);
    expect([...toSphere(['a'], new Map([['a', { x: 5, y: 5 }]]))]).toEqual([0, 0, -1]);
    // A note with no position yet sits at the front instead of NaN.
    expect([...toSphere(['a'], new Map())]).toEqual([0, 0, -1]);
    // Broken numbers count as no position.
    const odd = toSphere(['a', 'b'], new Map([['a', { x: Number.NaN, y: 0 }], ['b', { x: 3, y: Infinity }]]));
    expect([...odd].every(Number.isFinite)).toBe(true);
  });

  it('keeps farther notes farther round the sphere', () => {
    const ids = ['c', 'a', 'b'];
    const pos = new Map([
      ['c', { x: 0, y: 0 }],
      ['a', { x: 10, y: 0 }],
      ['b', { x: 50, y: 0 }],
    ]);
    const out = toSphere(ids, pos);
    expect(out[5]).toBeLessThan(out[8] ?? 0);
  });
});

describe('turning and drawing', () => {
  it('turns any note to the front', () => {
    for (const p of [
      [0.3, 0.4, Math.sqrt(1 - 0.25)],
      [-0.6, -0.7, -Math.sqrt(1 - 0.85)],
      [0, 0.99, Math.sqrt(1 - 0.9801)],
    ] as Vec3[]) {
      const a = frontAngles(...p);
      const q = apply(rotation(a.yaw, a.pitch), ...p);
      expect(q[0]).toBeCloseTo(0, 6);
      expect(q[1]).toBeCloseTo(0, 6);
      expect(q[2]).toBeCloseTo(-1, 6);
    }
  });

  it('gives WebGL the same matrix in column order', () => {
    const m = rotation(0.4, -0.2);
    const c = columns(m);
    expect(c[1]).toBeCloseTo(m[3] ?? 0, 6);
    expect(c[3]).toBeCloseTo(m[1] ?? 0, 6);
    expect(c[8]).toBeCloseTo(m[8] ?? 0, 6);
  });

  it('sizes the sphere by its outline on screen', () => {
    const s = scaleFor(250);
    expect(outlineRadius(s)).toBeCloseTo(250, 6);
    const front = project([0, 0, -1], { cx: 100, cy: 50, scale: s });
    expect(front).toMatchObject({ x: 100, y: 50, z: -1 });
    expect(front.k).toBeCloseTo(CAM / (CAM - 1), 6);
    // Up in the scene is up on screen.
    expect(project([0, 0.5, 0], { cx: 0, cy: 0, scale: s }).y).toBeLessThan(0);
  });

  it('draws links as smooth great-circle curves on the sphere', () => {
    const a: Vec3 = [0, 0, -1];
    const b: Vec3 = [1, 0, 0];
    const pts = arc(a, b);
    // Fine enough to look like one curve (about 2 degrees a step), ends on the notes.
    expect(pts.length).toBeGreaterThanOrEqual(45);
    expect(pts[0]?.[2]).toBeCloseTo(-1.01, 6);
    expect(pts.at(-1)?.[0]).toBeCloseTo(1.01, 6);
    // Every point sits on the sphere, just above the dust.
    for (const p of pts) expect(len(p)).toBeCloseTo(1.01, 6);
    // Opposite notes still get a path (no NaN).
    for (const p of arc([0, 0, -1], [0, 0, 1])) expect(p.every(Number.isFinite)).toBe(true);
    expect(arc(a, a, 3)).toHaveLength(4);
    expect(arc(a, [0, 0.03, -1]).length).toBe(5);
  });
});

describe('decoration', () => {
  it('is the same every time and has dust, rings and the logo', () => {
    const one = decoration(false);
    const two = decoration(false);
    expect([...one.points.slice(0, 50)]).toEqual([...two.points.slice(0, 50)]);
    const kinds = new Set<number>();
    for (let i = 3; i < one.points.length; i += 5) kinds.add(one.points[i] ?? -1);
    expect([...kinds].sort()).toEqual(Object.values(KIND).sort());
    expect(one.sphere).toBe(1800 + 320 + 380);
    expect(decoration(true).count).toBeLessThan(one.count);
    expect(decoration(false, seeded(1), 0.5).sphere).toBe(900 + 320 + 380);
    // The graph leaves the orbit rings out (version B).
    expect(decoration(false, seeded(1), 1, false).sphere).toBe(1800);
  });

  it('keeps the logo inside its art box with both faces', () => {
    const pts = logoPoints(false);
    expect(pts.length).toBeGreaterThan(500);
    for (const p of pts) {
      expect(Math.abs(p.x)).toBeLessThanOrEqual(112);
      expect(Math.abs(p.y)).toBeLessThanOrEqual(116);
    }
    expect(pts.some((p) => p.z === 1)).toBe(true);
    expect(pts.some((p) => p.z === -1)).toBe(true);
  });
});

describe('twinkle seeds', () => {
  it('gives each note its own stable seed in [0, 1)', () => {
    const a = seedOf('notes/a.md');
    expect(seedOf('notes/a.md')).toBe(a);
    expect(seedOf('notes/b.md')).not.toBe(a);
    for (const id of ['', 'x', 'notes/Mạng/VLAN kế toán.md']) {
      expect(seedOf(id)).toBeGreaterThanOrEqual(0);
      expect(seedOf(id)).toBeLessThan(1);
    }
  });
});

describe('graph colours and labels', () => {
  it('reads CSS colours', () => {
    expect(toRgb('#fff')).toEqual([1, 1, 1]);
    expect(toRgb('#0a93f0')[2]).toBeCloseTo(240 / 255, 6);
    expect(toRgb('rgb(255, 0, 51)')).toEqual([1, 0, 0.2]);
    expect(toRgb('rgb(255 0 51)')).toEqual([1, 0, 0.2]);
    expect(toRgb('var(--x)')).toEqual([0.5, 0.55, 0.62]);
    expect(isDarkColor('#020817')).toBe(true);
    expect(isDarkColor('#f8fbff')).toBe(false);
  });

  it('skips labels that would cover another, never the open note', () => {
    const fill = vi.fn();
    const ctx = {
      font: '',
      textAlign: '',
      textBaseline: '',
      lineJoin: '',
      lineWidth: 0,
      strokeStyle: '',
      fillStyle: '',
      globalAlpha: 1,
      measureText: (s: string) => ({ width: s.length * 6 }),
      strokeText: vi.fn(),
      fillText: fill,
    } as unknown as CanvasRenderingContext2D;
    const colors = { bg: '#fff', ink: '#000', font: 'x' } as GraphColors;
    const drawn = drawLabels(
      ctx,
      [
        { text: 'Open note', x: 100, y: 100, strong: true },
        { text: 'Neighbour', x: 104, y: 102, strong: false },
        { text: 'Hover', x: 102, y: 101, strong: true },
        { text: 'Far away', x: 400, y: 300, strong: false },
        { text: 'x'.repeat(60), x: 700, y: 300, strong: false },
      ],
      colors,
    );
    expect(drawn).toBe(4);
    expect(fill.mock.calls.map((c) => c[0])).toEqual(['Open note', 'Hover', 'Far away', `${'x'.repeat(47)}…`]);
  });
});

describe('outlineLight (v0.1.19)', () => {
  it('runs along the outline: two lights half a turn apart, dark elsewhere', () => {
    // At t = 0 the lights sit at s = 0 and s = 0.5 and the middle between them is dark.
    expect(outlineLight(0, 0)).toBeGreaterThan(0.9);
    expect(outlineLight(0.5, 0)).toBeGreaterThan(0.9);
    expect(outlineLight(0.25, 0)).toBe(0);
    // Later the light has moved on along the outline.
    expect(outlineLight(0.16 * 2, 2)).toBeGreaterThan(0.9);
    expect(outlineLight(0, 2)).toBeLessThan(0.5);
  });
});
