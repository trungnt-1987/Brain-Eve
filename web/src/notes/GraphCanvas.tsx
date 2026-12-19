// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The flat Second Brain graph (2D), drawn on a canvas so a few thousand notes stay smooth. Since
// 27/11/2026 it has the Eve One sphere look the owner asked for: glowing dots, dotted links and
// orbits, dust and the E-Core logo behind the notes, a running light along the open note's links.
// It is also what shows when the 3D sphere (GraphSphere) cannot run. Colours come from the
// page's CSS variables, so the six palettes and dark mode apply without extra code. The canvas is a picture for screen readers; the search box and the list view are
// the keyboard way in (WCAG 2.1 AA, round 9 T2).
import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef } from 'react';

import type { GroupId } from './groups';
import { drawLabels, type GraphColors, graphColors, type Label, prefersReducedMotion, toRgb } from './graphStyle';
import type { Pos } from './layout';
import { logoPoints, outlineLight, seeded, seedOf } from './sphere';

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
/** Above this many notes the flat graph stays still (no twinkle, no running light) to spare the CPU. */
const TWINKLE_MAX = 1500;
const MAX_K = 4;
/** Dot radius by number of links; 20% smaller since 27/11/2026 (version B, owner's request). */
const radiusOf = (degree: number) => 0.8 * Math.min(14, 4 + Math.sqrt(degree) * 1.7);

/** Middle and size of the picture (98% of the notes inside ``r``), for the backdrop. */
function extentOf(ps: ReadonlyMap<string, Pos>): { x: number; y: number; r: number } {
  let x = 0;
  let y = 0;
  for (const p of ps.values()) {
    x += p.x;
    y += p.y;
  }
  const n = ps.size || 1;
  x /= n;
  y /= n;
  const d = [...ps.values()].map((p) => Math.hypot(p.x - x, p.y - y)).sort((a, b) => a - b);
  return { x, y, r: Math.max(120, (d[Math.floor(d.length * 0.98)] ?? 0) + 40) };
}

/** Dust on a disc (sunflower spiral) and the logo's front face, built once. */
let backdrop: { dust: Float32Array; logo: { x: number; y: number; edge: boolean; s: number }[] } | null = null;
function backdropPoints() {
  if (backdrop) return backdrop;
  const rand = seeded(5);
  const n = 900;
  const dust = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) {
    const r = Math.sqrt((i + 0.5) / n);
    const a = i * 2.39996;
    dust.set([Math.cos(a) * r, Math.sin(a) * r, rand()], i * 3);
  }
  const logo = logoPoints(false)
    .filter((p) => p.z === 1 && p.kind <= 5)
    .map((p) => ({ x: p.x / 225, y: -p.y / 225, edge: p.kind <= 3, s: p.s }));
  backdrop = { dust, logo };
  return backdrop;
}

/** The sphere's look, flat: dust thinning towards the middle, the logo in the centre with a light
 * running along its outline. v0.1.19 (Trung 19/12): the logo is sharper (solid round dots on the
 * outline, a clearer lattice); the dust and everything else stay as they were. */
function paintBackdrop(ctx: CanvasRenderingContext2D, cx: number, cy: number, r: number, c: GraphColors, t = 0) {
  const { dust, logo } = backdropPoints();
  const R = r * 1.08;
  ctx.fillStyle = c.fx[0];
  for (let i = 0; i < dust.length; i += 3) {
    const dx = dust[i] ?? 0;
    const dy = dust[i + 1] ?? 0;
    const edge = Math.hypot(dx, dy);
    // Round dust dots, 20% larger and brighter than the first version (owner's request, 27/11).
    ctx.globalAlpha = Math.min(
      1,
      1.2 * (c.dark ? 0.55 : 0.45) * (0.15 + 0.85 * Math.min(1, Math.max(0, (edge - 0.45) / 0.4))) * (0.6 + 0.4 * (dust[i + 2] ?? 0)),
    );
    ctx.beginPath();
    ctx.arc(cx + dx * R, cy + dy * R, 0.96, 0, Math.PI * 2);
    ctx.fill();
  }
  const size = Math.min(r * 0.62, 320);
  // The lattice inside the logo first, then the outline on top so it stays crisp.
  ctx.fillStyle = c.fx[0];
  ctx.globalAlpha = c.dark ? 0.4 : 0.34;
  for (const p of logo) {
    if (p.edge) continue;
    ctx.fillRect(cx + p.x * size - 0.8, cy + p.y * size - 0.8, 1.6, 1.6);
  }
  for (const p of logo) {
    if (!p.edge) continue;
    const px = cx + p.x * size;
    const py = cy + p.y * size;
    ctx.globalAlpha = c.dark ? 0.9 : 0.85;
    ctx.fillStyle = c.fx[2];
    ctx.beginPath();
    ctx.arc(px, py, 1.15, 0, Math.PI * 2);
    ctx.fill();
    const u = t > 0 ? outlineLight(p.s, t) : 0;
    if (u > 0.03) {
      ctx.globalAlpha = Math.min(1, 0.35 + 0.65 * u);
      ctx.fillStyle = c.fx[3];
      ctx.beginPath();
      ctx.arc(px, py, 1.15 + 1.5 * u, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  ctx.globalAlpha = 1;
}

/** A soft round glow in a note's colour, drawn once per colour and reused. */
const glows = new Map<string, HTMLCanvasElement | null>();
function glowSprite(color: string, dark: boolean): HTMLCanvasElement | null {
  const key = `${color}|${dark ? 1 : 0}`;
  if (glows.has(key)) return glows.get(key) ?? null;
  const sprite = document.createElement('canvas');
  sprite.width = sprite.height = 64;
  const g = sprite.getContext('2d');
  if (!g) {
    glows.set(key, null);
    return null;
  }
  const [r, gr, b] = toRgb(color).map((v) => Math.round(v * 255));
  const grad = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  grad.addColorStop(0, `rgba(${r},${gr},${b},${dark ? 0.55 : 0.3})`);
  grad.addColorStop(0.4, `rgba(${r},${gr},${b},${dark ? 0.2 : 0.1})`);
  grad.addColorStop(1, `rgba(${r},${gr},${b},0)`);
  g.fillStyle = grad;
  g.fillRect(0, 0, 64, 64);
  glows.set(key, sprite);
  return sprite;
}

export const GraphCanvas = forwardRef<GraphCanvasHandle, GraphCanvasProps>(function GraphCanvas(props, ref) {
  const { nodes, links, positions, selected, matches, label, onSelect, onMoved } = props;
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const view = useRef<View>({ k: 1, x: 0, y: 0 });
  const fitted = useRef(false);
  const hover = useRef<number>(-1);
  const frame = useRef(0);
  /** Timer for the next frame of the running light. */
  const anim = useRef(0);
  /** Colours are read again only when the theme or palette changes. */
  const colorCache = useRef<GraphColors | null>(null);
  /** The backdrop's centre and size, worked out once per set of positions. */
  const extent = useRef<{ ps: ReadonlyMap<string, Pos>; size: number; area: { x: number; y: number; r: number } } | null>(null);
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
    const c = (colorCache.current ??= graphColors(canvas));
    const still = prefersReducedMotion();
    const twinkle = !still && live.current.nodes.length <= TWINKLE_MAX;
    const t = still ? 0 : performance.now() / 1000;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, box.width, box.height);

    const sx = (p: Pos) => p.x * v.k + v.x;
    const sy = (p: Pos) => p.y * v.k + v.y;
    const selIndex = sel ? ns.findIndex((n) => n.id === sel) : -1;
    const focus = hover.current >= 0 ? hover.current : selIndex;
    const near = neighbours(focus);
    const lit = (i: number) => !m || m.has(ns[i]?.id ?? '');

    // Behind the notes: a ring of dust, two dotted orbits and the E-Core logo, as on the sphere.
    if (extent.current?.ps !== ps || extent.current.size !== ps.size) extent.current = { ps, size: ps.size, area: extentOf(ps) };
    const area = extent.current.area;
    paintBackdrop(ctx, area.x * v.k + v.x, area.y * v.k + v.y, area.r * v.k, c, t);

    // Links: thin, faint straight lines behind the notes. The open note's links carry a running light.
    ctx.lineCap = 'round';
    ctx.lineWidth = 1;
    for (const dim of [true, false]) {
      ctx.beginPath();
      for (const [a, b] of ls) {
        if (a === focus || b === focus || (lit(a) && lit(b)) === dim) continue;
        const pa = ps.get(ns[a]?.id ?? '');
        const pb = ps.get(ns[b]?.id ?? '');
        if (!pa || !pb) continue;
        ctx.moveTo(sx(pa), sy(pa));
        ctx.lineTo(sx(pb), sy(pb));
      }
      ctx.strokeStyle = c.fx[1];
      ctx.globalAlpha = dim ? 0.05 : c.dark ? 0.3 : 0.28;
      ctx.stroke();
    }
    if (focus >= 0) {
      const pf = ps.get(ns[focus]?.id ?? '');
      for (const j of near) {
        const pj = ps.get(ns[j]?.id ?? '');
        if (!pf || !pj) continue;
        ctx.setLineDash([]);
        ctx.globalAlpha = 0.45;
        ctx.strokeStyle = c.fx[3];
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.moveTo(sx(pf), sy(pf));
        ctx.lineTo(sx(pj), sy(pj));
        ctx.stroke();
        // Dots running from the open note to its neighbours.
        ctx.setLineDash([0, 9]);
        ctx.lineDashOffset = -((t * 22) % 9);
        ctx.globalAlpha = 1;
        ctx.lineWidth = 3.4;
        ctx.beginPath();
        ctx.moveTo(sx(pf), sy(pf));
        ctx.lineTo(sx(pj), sy(pj));
        ctx.stroke();
      }
      ctx.lineDashOffset = 0;
    }
    ctx.setLineDash([]);

    const hub = ns.reduce((top, n) => Math.max(top, n.degree), 5) * 0.6;
    const narrow = box.width < 560;
    const labels: Label[] = [];
    const late: Label[] = [];
    ns.forEach((node, i) => {
      const p = ps.get(node.id);
      if (!p) return;
      const x = sx(p);
      const y = sy(p);
      const r = radiusOf(node.degree) * Math.min(1.6, Math.max(0.7, v.k));
      const on = lit(i);
      // Each note twinkles like a star at its own pace (still when motion is reduced); the open
      // note stays bright.
      const seed = seedOf(node.id);
      const shine = twinkle && i !== selIndex ? 0.5 + 0.5 * Math.sin(t * (0.6 + 1.2 * ((seed * 7.31) % 1)) + seed * Math.PI * 2) : 1;
      if (node.missing) {
        ctx.globalAlpha = (on ? 0.9 : 0.25) * (0.45 + 0.55 * shine);
        ctx.setLineDash([0, 3.4]);
        ctx.strokeStyle = c.muted;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.stroke();
        ctx.setLineDash([]);
      } else {
        const color = c.cats[node.color] ?? c.muted;
        const glow = glowSprite(color, c.dark);
        if (glow) {
          ctx.globalAlpha = (on ? 1 : 0.2) * (0.25 + 0.75 * shine);
          if (c.dark) ctx.globalCompositeOperation = 'lighter';
          ctx.drawImage(glow, x - r * 2.6, y - r * 2.6, r * 5.2, r * 5.2);
          ctx.globalCompositeOperation = 'source-over';
        }
        ctx.globalAlpha = (on ? 1 : 0.18) * (0.45 + 0.55 * shine);
        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fill();
        ctx.strokeStyle = c.dark ? 'rgba(255,255,255,0.45)' : c.bg;
        ctx.lineWidth = 1.2;
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
      if (i === selIndex) {
        const beat = still ? 0 : Math.sin(t * 3);
        ctx.strokeStyle = c.fx[3];
        ctx.lineWidth = 2.4;
        ctx.beginPath();
        ctx.arc(x, y, r + 5 + beat * 1.2, 0, Math.PI * 2);
        ctx.stroke();
        ctx.globalAlpha = 0.35;
        ctx.setLineDash([0, 4]);
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(x, y, r + 11 + beat * 2, 0, Math.PI * 2);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.globalAlpha = 1;
      } else if (i === hover.current) {
        ctx.strokeStyle = c.muted;
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.arc(x, y, r + 4, 0, Math.PI * 2);
        ctx.stroke();
      }
      const label: Label = { text: node.title, x, y: y + r + 14, strong: i === selIndex || i === hover.current };
      if (label.strong) labels.unshift(label);
      else if ((!narrow && near.has(i)) || (m !== null && m.has(node.id) && m.size <= 40)) labels.push(label);
      else if ((!narrow && node.degree >= hub && v.k >= 0.6) || v.k >= 1.8) late.push(label);
    });
    drawLabels(ctx, [...labels, ...late], c, 200);

    // The twinkle and the running light need more frames; a large graph or "reduce motion"
    // stays still. About 25 frames a second is plenty.
    if (anim.current) window.clearTimeout(anim.current);
    anim.current = 0;
    if (twinkle && !document.hidden) {
      anim.current = window.setTimeout(() => {
        anim.current = 0;
        if (!frame.current) frame.current = requestAnimationFrame(draw);
      }, 40);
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
    const retheme = () => {
      colorCache.current = null;
      redraw();
    };
    const theme = new MutationObserver(retheme);
    theme.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'data-palette', 'style', 'class'] });
    const scheme = window.matchMedia?.('(prefers-color-scheme: dark)');
    scheme?.addEventListener?.('change', retheme);
    return () => {
      resize?.disconnect();
      window.removeEventListener('resize', redraw);
      theme.disconnect();
      scheme?.removeEventListener?.('change', retheme);
      if (frame.current) cancelAnimationFrame(frame.current);
      frame.current = 0;
      if (anim.current) window.clearTimeout(anim.current);
      anim.current = 0;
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
