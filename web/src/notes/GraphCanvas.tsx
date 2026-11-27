// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The big Second Brain graph (mockup v4): drawn on a canvas so a few thousand notes stay smooth.
// Colours come from the page's CSS variables, so the six palettes and dark mode apply without
// extra code. The canvas is a picture for screen readers; the search box and the list view are
// the keyboard way in (WCAG 2.1 AA, round 9 T2).
import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef } from 'react';

import { CATEGORY_COLORS, type GroupId } from './groups';
import type { Pos } from './layout';

export interface GraphNodeView {
  id: string;
  title: string;
  group: GroupId;
  /** Colour index of the note's folder (categoryColors). */
  color: number;
  missing: boolean;
  degree: number;
}

export interface GraphCanvasProps {
  nodes: readonly GraphNodeView[];
  /** Index pairs into nodes. */
  links: readonly (readonly [number, number])[];
  positions: Map<string, Pos>;
  selected: string | null;
  /** Nodes that match the search; null when the box is empty. */
  matches: ReadonlySet<string> | null;
  label: string;
  onSelect: (id: string) => void;
  /** A node was dragged to a new place (to remember it). */
  onMoved: () => void;
}

export interface GraphCanvasHandle {
  zoom: (factor: number) => void;
  fit: () => void;
  /** Bring a node into view without changing the zoom. */
  reveal: (id: string) => void;
}

interface View {
  k: number;
  x: number;
  y: number;
}

const MIN_K = 0.08;
const MAX_K = 4;
const radiusOf = (degree: number) => Math.min(14, 4 + Math.sqrt(degree) * 1.7);

function cssColor(el: Element, name: string, fallback: string): string {
  return getComputedStyle(el).getPropertyValue(name).trim() || fallback;
}

export const GraphCanvas = forwardRef<GraphCanvasHandle, GraphCanvasProps>(function GraphCanvas(props, ref) {
  const { nodes, links, positions, selected, matches, label, onSelect, onMoved } = props;
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const view = useRef<View>({ k: 1, x: 0, y: 0 });
  const fitted = useRef(false);
  const hover = useRef<number>(-1);
  const frame = useRef(0);
  const drag = useRef<{ mode: 'pan' | 'node'; index: number; sx: number; sy: number; moved: boolean } | null>(null);
  // The latest props for the event handlers and the drawing (which run outside React renders).
  const live = useRef(props);
  live.current = props;

  const neighbours = useCallback((index: number): Set<number> => {
    const out = new Set<number>();
    if (index < 0) return out;
    for (const [a, b] of live.current.links) {
      if (a === index) out.add(b);
      else if (b === index) out.add(a);
    }
    return out;
  }, []);

  const draw = useCallback(() => {
    frame.current = 0;
    const canvas = canvasRef.current;
    if (!canvas) return;
    const box = canvas.getBoundingClientRect();
    if (!box.width || !box.height) return;
    const dpr = window.devicePixelRatio || 1;
    const w = Math.round(box.width * dpr);
    const h = Math.round(box.height * dpr);
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const { nodes: ns, links: ls, positions: ps, selected: sel, matches: m } = live.current;
    const v = view.current;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, box.width, box.height);

    const colors: string[] = [];
    for (let c = 0; c < CATEGORY_COLORS; c++) colors.push(cssColor(canvas, `--cat-${c}`, '#52647b'));
    const line = cssColor(canvas, '--line', '#d8e2ef');
    const brand = cssColor(canvas, '--brand', '#2567cb');
    const ink = cssColor(canvas, '--ink', '#172941');
    const muted = cssColor(canvas, '--muted', '#52647b');
    const bg = cssColor(canvas, '--bg', '#f8fbff');
    const font = cssColor(canvas, '--f-body', 'system-ui');

    const sx = (p: Pos) => p.x * v.k + v.x;
    const sy = (p: Pos) => p.y * v.k + v.y;
    const selIndex = sel ? ns.findIndex((n) => n.id === sel) : -1;
    const focus = hover.current >= 0 ? hover.current : selIndex;
    const near = neighbours(focus);
    const lit = (i: number) => !m || m.has(ns[i]?.id ?? '');

    ctx.lineCap = 'round';
    for (const [a, b] of ls) {
      const pa = ps.get(ns[a]?.id ?? '');
      const pb = ps.get(ns[b]?.id ?? '');
      if (!pa || !pb) continue;
      const on = a === focus || b === focus;
      ctx.globalAlpha = on ? 1 : lit(a) && lit(b) ? 0.9 : 0.15;
      ctx.strokeStyle = on ? brand : line;
      ctx.lineWidth = on ? 2 : 1.2;
      ctx.beginPath();
      ctx.moveTo(sx(pa), sy(pa));
      ctx.lineTo(sx(pb), sy(pb));
      ctx.stroke();
    }

    const hub = Math.max(5, ...ns.map((n) => n.degree)) * 0.6;
    const narrow = box.width < 560;
    const labels: [string, number, number, boolean][] = [];
    ns.forEach((node, i) => {
      const p = ps.get(node.id);
      if (!p) return;
      const x = sx(p);
      const y = sy(p);
      const r = radiusOf(node.degree) * Math.min(1.6, Math.max(0.7, v.k));
      ctx.globalAlpha = lit(i) ? 1 : 0.18;
      if (node.missing) {
        ctx.setLineDash([3, 3]);
        ctx.strokeStyle = muted;
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.stroke();
        ctx.setLineDash([]);
      } else {
        ctx.fillStyle = colors[node.color] ?? muted;
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fill();
      }
      if (i === selIndex) {
        ctx.strokeStyle = brand;
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.arc(x, y, r + 4, 0, Math.PI * 2);
        ctx.stroke();
      } else if (i === hover.current) {
        ctx.strokeStyle = muted;
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.arc(x, y, r + 3, 0, Math.PI * 2);
        ctx.stroke();
      }
      const show =
        i === selIndex ||
        i === hover.current ||
        (!narrow && near.has(i)) ||
        (m !== null && m.has(node.id) && m.size <= 40) ||
        (!narrow && node.degree >= hub && v.k >= 0.6) ||
        v.k >= 1.8;
      if (show) labels.push([node.title, x, y + r + 14, i === selIndex]);
    });

    ctx.globalAlpha = 1;
    ctx.textAlign = 'center';
    ctx.lineJoin = 'round';
    for (const [text, x, y, bold] of labels) {
      ctx.font = `${bold ? 600 : 500} 12px ${font}`;
      ctx.lineWidth = 4;
      ctx.strokeStyle = bg;
      ctx.strokeText(text, x, y);
      ctx.fillStyle = ink;
      ctx.fillText(text, x, y);
    }
  }, [neighbours]);

  const redraw = useCallback(() => {
    if (!frame.current) frame.current = requestAnimationFrame(draw);
  }, [draw]);

  const fit = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const box = canvas.getBoundingClientRect();
    const ps = [...live.current.positions.values()];
    if (!box.width || !box.height || ps.length === 0) return;
    let x0 = Infinity;
    let x1 = -Infinity;
    let y0 = Infinity;
    let y1 = -Infinity;
    for (const p of ps) {
      x0 = Math.min(x0, p.x);
      x1 = Math.max(x1, p.x);
      y0 = Math.min(y0, p.y);
      y1 = Math.max(y1, p.y);
    }
    // Room for the search box on top and the controls at the bottom.
    const top = box.width < 560 ? 130 : 96;
    const pad = 48;
    const k = Math.max(
      MIN_K,
      Math.min(1.6, (box.width - 2 * pad) / Math.max(1, x1 - x0), (box.height - top - pad) / Math.max(1, y1 - y0)),
    );
    view.current = {
      k,
      x: box.width / 2 - ((x0 + x1) / 2) * k,
      y: top + (box.height - top - pad) / 2 - ((y0 + y1) / 2) * k,
    };
    fitted.current = true;
    redraw();
  }, [redraw]);

  const zoomAt = useCallback(
    (factor: number, cx?: number, cy?: number) => {
      const canvas = canvasRef.current;
      if (!canvas) return;
      const box = canvas.getBoundingClientRect();
      const px = cx ?? box.width / 2;
      const py = cy ?? box.height / 2;
      const v = view.current;
      const k = Math.max(MIN_K, Math.min(MAX_K, v.k * factor));
      view.current = { k, x: px - ((px - v.x) / v.k) * k, y: py - ((py - v.y) / v.k) * k };
      redraw();
    },
    [redraw],
  );

  useImperativeHandle(
    ref,
    () => ({
      zoom: (factor) => zoomAt(factor),
      fit,
      reveal: (id) => {
        const canvas = canvasRef.current;
        const p = live.current.positions.get(id);
        if (!canvas || !p) return;
        const box = canvas.getBoundingClientRect();
        const v = view.current;
        const x = p.x * v.k + v.x;
        const y = p.y * v.k + v.y;
        if (x < 40 || y < 110 || x > box.width - 40 || y > box.height - 40) {
          view.current = { ...v, x: box.width / 2 - p.x * v.k, y: box.height / 2 - p.y * v.k };
        }
        redraw();
      },
    }),
    [fit, redraw, zoomAt],
  );

  // Fit once the first data is in, redraw on any change.
  useEffect(() => {
    if (!fitted.current && positions.size > 0) fit();
    else redraw();
  }, [nodes, links, positions, selected, matches, fit, redraw]);

  // Size changes (panel opened or dragged), theme and palette changes.
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    // Older browsers (and test DOMs) without ResizeObserver redraw on window resizes instead.
    const resize = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => redraw());
    resize?.observe(canvas);
    if (!resize) window.addEventListener('resize', redraw);
    const theme = new MutationObserver(() => redraw());
    theme.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'data-palette', 'style', 'class'] });
    const scheme = window.matchMedia?.('(prefers-color-scheme: dark)');
    scheme?.addEventListener?.('change', redraw);
    return () => {
      resize?.disconnect();
      window.removeEventListener('resize', redraw);
      theme.disconnect();
      scheme?.removeEventListener?.('change', redraw);
      if (frame.current) cancelAnimationFrame(frame.current);
      frame.current = 0;
    };
  }, [redraw]);

  const hit = useCallback((clientX: number, clientY: number): number => {
    const canvas = canvasRef.current;
    if (!canvas) return -1;
    const box = canvas.getBoundingClientRect();
    const x = clientX - box.left;
    const y = clientY - box.top;
    const v = view.current;
    const { nodes: ns, positions: ps } = live.current;
    let best = -1;
    let bestD = Infinity;
    ns.forEach((node, i) => {
      const p = ps.get(node.id);
      if (!p) return;
      const r = radiusOf(node.degree) * Math.min(1.6, Math.max(0.7, v.k)) + 6;
      const d = (p.x * v.k + v.x - x) ** 2 + (p.y * v.k + v.y - y) ** 2;
      if (d <= r * r && d < bestD) {
        best = i;
        bestD = d;
      }
    });
    return best;
  }, []);

  function onPointerDown(e: React.PointerEvent<HTMLCanvasElement>) {
    const index = hit(e.clientX, e.clientY);
    drag.current = { mode: index >= 0 ? 'node' : 'pan', index, sx: e.clientX, sy: e.clientY, moved: false };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  }

  function onPointerMove(e: React.PointerEvent<HTMLCanvasElement>) {
    const d = drag.current;
    if (!d) {
      const index = hit(e.clientX, e.clientY);
      if (index !== hover.current) {
        hover.current = index;
        e.currentTarget.style.cursor = index >= 0 ? 'pointer' : 'grab';
        redraw();
      }
      return;
    }
    const dx = e.clientX - d.sx;
    const dy = e.clientY - d.sy;
    if (!d.moved && Math.hypot(dx, dy) < 4) return;
    d.moved = true;
    d.sx = e.clientX;
    d.sy = e.clientY;
    const v = view.current;
    if (d.mode === 'pan') {
      view.current = { ...v, x: v.x + dx, y: v.y + dy };
    } else {
      const id = live.current.nodes[d.index]?.id;
      const p = id ? live.current.positions.get(id) : undefined;
      if (id && p) live.current.positions.set(id, { x: p.x + dx / v.k, y: p.y + dy / v.k });
    }
    redraw();
  }

  function onPointerUp() {
    const d = drag.current;
    drag.current = null;
    if (!d) return;
    if (!d.moved && d.index >= 0) {
      const id = live.current.nodes[d.index]?.id;
      if (id) onSelect(id);
    } else if (d.moved && d.mode === 'node') onMoved();
  }

  function onWheel(e: React.WheelEvent<HTMLCanvasElement>) {
    const box = e.currentTarget.getBoundingClientRect();
    zoomAt(Math.exp(-e.deltaY * 0.0015), e.clientX - box.left, e.clientY - box.top);
  }

  return (
    <canvas
      ref={canvasRef}
      className="sb-canvas"
      role="img"
      aria-label={label}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={() => (drag.current = null)}
      onPointerLeave={() => {
        if (!drag.current && hover.current >= 0) {
          hover.current = -1;
          redraw();
        }
      }}
      onWheel={onWheel}
    />
  );
});
