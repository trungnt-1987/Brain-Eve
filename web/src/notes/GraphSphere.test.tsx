// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The 3D graph with a stand-in for WebGL (the test DOM has none): buffers, clicks, and the
// fall back to the flat graph.
import { act, fireEvent, render, screen } from '@testing-library/react';
import { createRef } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { GraphCanvasHandle, GraphNodeView } from './GraphCanvas';
import { GraphSphere } from './GraphSphere';
import { graphScreen } from './sphere';
import { createRenderer, DOT_STRIDE, type SphereRenderer } from './sphereGl';

vi.mock('./sphereGl', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./sphereGl')>()),
  createRenderer: vi.fn(),
}));

const W = 800;
const H = 600;

function fakeRenderer() {
  return {
    setDecoration: vi.fn(),
    setColors: vi.fn(),
    setDots: vi.fn(),
    setLines: vi.fn(),
    draw: vi.fn(),
    destroy: vi.fn(),
  } satisfies SphereRenderer;
}

const NODES: GraphNodeView[] = [
  { id: 'mid.md', title: 'Middle', group: 'notes', color: 0, missing: false, degree: 2 },
  { id: 'east.md', title: 'East', group: 'notes', color: 1, missing: false, degree: 1 },
  { id: 'missing:x', title: 'x', group: 'missing', color: 0, missing: true, degree: 1 },
];
const LINKS = [
  [0, 1],
  [0, 2],
] as const;
const POSITIONS = new Map([
  ['mid.md', { x: 0, y: 0 }],
  ['east.md', { x: 90, y: 0 }],
  ['missing:x', { x: -90, y: 0 }],
]);

function mount(extra: { selected?: string | null } = {}) {
  const props = {
    nodes: NODES,
    links: LINKS,
    positions: POSITIONS,
    selected: null,
    matches: null,
    label: 'Graph',
    onSelect: vi.fn<(id: string) => void>(),
    onMoved: vi.fn(),
    onUnavailable: vi.fn(),
    ...extra,
  };
  const ref = createRef<GraphCanvasHandle>();
  const view = render(<GraphSphere ref={ref} {...props} />);
  return { props, ref, view };
}

/** Let a few animation frames run. */
async function frames(n = 3) {
  for (let i = 0; i < n; i++) {
    await act(() => new Promise((resolve) => requestAnimationFrame(() => resolve(undefined))));
  }
}

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(W);
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(H);
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('GraphSphere', () => {
  it('hands the notes and links to WebGL and draws', async () => {
    const r = fakeRenderer();
    vi.mocked(createRenderer).mockReturnValue(r);
    mount();
    expect(screen.getByRole('img', { name: 'Graph' })).toBeInTheDocument();
    expect(r.setDecoration).toHaveBeenCalledTimes(1);
    const notes = r.setDots.mock.calls.filter((c) => c[0] === 'notes').at(-1)?.[1] as Float32Array;
    expect(notes).toHaveLength(NODES.length * DOT_STRIDE);
    // The note not written yet is drawn hollow (mode 1).
    expect(notes[2 * DOT_STRIDE + 8]).toBe(1);
    const links = r.setLines.mock.calls.filter((c) => c[0] === 'links').at(-1)?.[1] as Float32Array;
    expect(links.length).toBeGreaterThan(0);
    await frames();
    expect(r.draw).toHaveBeenCalled();
    expect(r.draw.mock.calls.at(-1)?.[0]).toMatchObject({ width: W, height: H });
  });

  it('opens the note under the pointer, and a drag turns the sphere instead', async () => {
    vi.mocked(createRenderer).mockReturnValue(fakeRenderer());
    const { props } = mount();
    await frames();
    const canvas = screen.getByRole('img', { name: 'Graph' });
    vi.spyOn(canvas, 'getBoundingClientRect').mockReturnValue({ left: 0, top: 0, width: W, height: H } as DOMRect);
    // The middle of the picture faces the viewer, in the middle of the sphere.
    const s = graphScreen(W, H, 1);
    fireEvent.pointerDown(canvas, { clientX: s.cx, clientY: s.cy, pointerId: 1 });
    fireEvent.pointerUp(canvas, { clientX: s.cx, clientY: s.cy, pointerId: 1 });
    expect(props.onSelect).toHaveBeenCalledWith('mid.md');

    props.onSelect.mockClear();
    fireEvent.pointerDown(canvas, { clientX: s.cx, clientY: s.cy, pointerId: 1 });
    fireEvent.pointerMove(canvas, { clientX: s.cx + 60, clientY: s.cy, pointerId: 1 });
    fireEvent.pointerUp(canvas, { clientX: s.cx + 60, clientY: s.cy, pointerId: 1 });
    expect(props.onSelect).not.toHaveBeenCalled();
  });

  it('lights the open note and its links', async () => {
    const r = fakeRenderer();
    vi.mocked(createRenderer).mockReturnValue(r);
    const { ref } = mount({ selected: 'mid.md' });
    const focus = r.setDots.mock.calls.filter((c) => c[0] === 'focus').at(-1)?.[1] as Float32Array;
    // Running light dots on both links, the ring round the open note, and the open note itself
    // drawn steady (seed -1: no twinkle) over the twinkling one.
    const modes = new Set<number>();
    let steady = 0;
    for (let i = 0; i < focus.length; i += DOT_STRIDE) {
      modes.add(focus[i + 8] ?? -1);
      if (focus[i + 8] === 0 && focus[i + 9] === -1) steady += 1;
    }
    expect([...modes].sort()).toEqual([0, 2, 3]);
    expect(steady).toBe(1);
    act(() => {
      ref.current?.reveal('east.md');
      ref.current?.zoom(1.25);
      ref.current?.fit();
      ref.current?.reveal('nobody');
    });
    await frames();
  });

  it('keeps the link arcs when the search changes, only their brightness', () => {
    const r = fakeRenderer();
    vi.mocked(createRenderer).mockReturnValue(r);
    const { props, ref, view } = mount();
    const before = r.setLines.mock.calls.filter((c) => c[0] === 'links').at(-1)?.[1] as Float32Array;
    const bright = before[3];
    view.rerender(<GraphSphere ref={ref} {...props} matches={new Set(['east.md'])} />);
    const after = r.setLines.mock.calls.filter((c) => c[0] === 'links').at(-1)?.[1] as Float32Array;
    expect(after).toBe(before);
    expect(after[3]).toBeLessThan(bright ?? 0);
  });

  it('lights at most 150 neighbours of a note with very many links', () => {
    const r = fakeRenderer();
    vi.mocked(createRenderer).mockReturnValue(r);
    const many: GraphNodeView[] = [{ id: 'hub.md', title: 'Hub', group: 'notes', color: 0, missing: false, degree: 400 }];
    const pos = new Map([['hub.md', { x: 0, y: 0 }]]);
    const links: [number, number][] = [];
    for (let i = 1; i <= 400; i++) {
      many.push({ id: `n${i}.md`, title: `N${i}`, group: 'notes', color: 1, missing: false, degree: 1 });
      pos.set(`n${i}.md`, { x: Math.cos(i) * (50 + i), y: Math.sin(i) * (50 + i) });
      links.push([0, i]);
    }
    const ref = createRef<GraphCanvasHandle>();
    render(
      <GraphSphere
        ref={ref}
        nodes={many}
        links={links}
        positions={pos}
        selected="hub.md"
        matches={null}
        label="Graph"
        onSelect={vi.fn()}
        onMoved={vi.fn()}
        onUnavailable={vi.fn()}
      />,
    );
    const focus = r.setDots.mock.calls.filter((c) => c[0] === 'focus').at(-1)?.[1] as Float32Array;
    let pulses = 0;
    for (let i = 8; i < focus.length; i += DOT_STRIDE) if (focus[i] === 3) pulses += 1;
    expect(pulses).toBeGreaterThan(0);
    expect(pulses).toBeLessThanOrEqual(150 * 25);
  });

  it('rests after half a minute untouched, and lives again when the pointer moves over it', () => {
    vi.useFakeTimers({ toFake: ['requestAnimationFrame', 'cancelAnimationFrame', 'performance'] });
    try {
      const r = fakeRenderer();
      vi.mocked(createRenderer).mockReturnValue(r);
      mount();
      vi.advanceTimersByTime(20_000);
      expect(r.draw).toHaveBeenCalled();
      vi.advanceTimersByTime(15_000);
      r.draw.mockClear();
      vi.advanceTimersByTime(20_000);
      expect(r.draw).not.toHaveBeenCalled();
      expect(vi.getTimerCount()).toBe(0);
      fireEvent.pointerMove(screen.getByRole('img', { name: 'Graph' }), { clientX: 5, clientY: 5 });
      vi.advanceTimersByTime(2000);
      expect(r.draw.mock.calls.length).toBeGreaterThan(20);
    } finally {
      vi.useRealTimers();
    }
  });

  it('hands over to the flat graph when WebGL cannot start or stops', () => {
    vi.mocked(createRenderer).mockReturnValue(null);
    const first = mount();
    expect(first.props.onUnavailable).toHaveBeenCalledTimes(1);
    first.view.unmount();

    const r = fakeRenderer();
    vi.mocked(createRenderer).mockReturnValue(r);
    const second = mount();
    expect(second.props.onUnavailable).not.toHaveBeenCalled();
    fireEvent(screen.getByRole('img', { name: 'Graph' }), new Event('webglcontextlost'));
    expect(second.props.onUnavailable).toHaveBeenCalledTimes(1);
    second.view.unmount();
    expect(r.destroy).toHaveBeenCalledTimes(1);
  });
});
