// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Second Brain graph as a turning sphere, in the Eve One sphere style the owner asked for on
// 27/11/2026: the notes are glowing dots on a sphere of dust, with two orbit rings and the
// E-Core logo as a point lattice at the core. Drag to turn it, the wheel or the buttons to zoom,
// click a note to open it; the light runs along the open note's links. Same props and handle as
// the flat GraphCanvas, which takes over when WebGL is missing or stops.
// The canvas is a picture for screen readers; the search box and the list view are the keyboard
// way in (WCAG 2.1 AA, round 9 T2). With "reduce motion" on, nothing moves by itself.
import { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef } from 'react';

import type { GraphCanvasHandle, GraphCanvasProps } from './GraphCanvas';
import { drawLabels, graphColors, type GraphColors, type Label, prefersReducedMotion, toRgb } from './graphStyle';
import { apply, arc, decoration, frontAngles, graphScreen, project, rotation, seedOf, toSphere, type Vec3 } from './sphere';
import { createRenderer, DOT_STRIDE, type Frame, LINE_STRIDE, SPRITE, type SphereRenderer } from './sphereGl';

export interface GraphSphereProps extends GraphCanvasProps {
  /** WebGL could not start, or stopped: the page shows the flat graph instead. */
  onUnavailable: () => void;
}

const MIN_ZOOM = 0.55;
const MAX_ZOOM = 5;
/** Turn speed when nobody is using the graph (radians a second), and how long "nobody" is. */
const SPIN = 0.05;
const IDLE_MS = 4000;
/** Untouched for this long the scene slows down over REST_SLOW_S seconds and rests: nothing is drawn. */
const REST_MS = 30_000;
const REST_SLOW_S = 2;
const REST_WAKE_S = 0.6;
/** The logo is a little smaller than in the hero, so the notes in front of it stay readable. */
const LOGO_SCALE = 0.82;
/** The time the still picture shows (logo turned a little, like the approved demo). */
const STILL_T = 2.4;

/** A note's place on the unit sphere. */
function pointOf(model: Float32Array, i: number): Vec3 {
  return [model[i * 3] ?? 0, model[i * 3 + 1] ?? 0, model[i * 3 + 2] ?? -1];
}

/** The open note, and the note whose links light up (the one under the pointer, else the open one). */
function focusOf(nodes: GraphCanvasProps['nodes'], selected: string | null, hovered: number) {
  const selIndex = selected ? nodes.findIndex((n) => n.id === selected) : -1;
  return { selIndex, focus: hovered >= 0 ? hovered : selIndex };
}

/** A note with thousands of links lights only its best-linked neighbours, so hovering it stays smooth. */
const FOCUS_MAX = 150;
/** Dots of the running light per link, at most. */
const PULSE_MAX = 24;
/** Frames a second once nothing moves but the dust and the logo (a note open, the turn stopped). */
const CALM_FPS = 30;

const diameterOf = (degree: number) => Math.min(18, 6 + Math.sqrt(degree) * 2.2);
const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));
const easeInOut = (x: number) => (x < 0.5 ? 4 * x * x * x : 1 - (-2 * x + 2) ** 3 / 2);

interface Tween {
  from: [number, number, number];
  to: [number, number, number];
  start: number;
  ms: number;
}

interface Motion {
  yaw: number;
  pitch: number;
  zoom: number;
  /** Turn speed left after a drag (radians a second). */
  vy: number;
  vp: number;
  tween: Tween | null;
}

export const GraphSphere = forwardRef<GraphCanvasHandle, GraphSphereProps>(function GraphSphere(props, ref) {
  const { nodes, links, positions, selected, matches, label } = props;
  const glRef = useRef<HTMLCanvasElement>(null);
  const textRef = useRef<HTMLCanvasElement>(null);
  const renderer = useRef<SphereRenderer | null>(null);
  const colors = useRef<GraphColors | null>(null);
  const motion = useRef<Motion>({ yaw: 0, pitch: 0, zoom: 1, vy: 0, vp: 0, tween: null });
  const size = useRef({ w: 0, h: 0 });
  const hover = useRef(-1);
  const inside = useRef(false);
  const touched = useRef(0);
  const visible = useRef(true);
  const reduced = useRef(false);
  /** Seconds the scene has lived: slows down and stops with ``pace``, goes on from there. */
  const clock = useRef(0);
  /** When the pointer last did anything here, or the picture was last shown or changed. */
  const stirred = useRef(0);
  /** 1: the scene lives; 0: it rests, and nothing is drawn. */
  const pace = useRef(1);
  /** The logo steps back (fades) while a note is open or a search runs, so the notes read clearly. */
  const logoFade = useRef(1);
  const last = useRef(0);
  const loop = useRef(0);
  /** Screen x, y, depth and dot radius of every note in the last frame (for clicks and labels). */
  const placed = useRef<Float32Array>(new Float32Array(0));
  const drag = useRef<{ index: number; x: number; y: number; moved: boolean; at: number } | null>(null);
  const live = useRef(props);
  live.current = props;
  /** Link arcs, built once per set of notes and links; a search only changes their alpha. */
  const linkGeo = useRef<{ model: Float32Array; links: GraphCanvasProps['links']; lines: Float32Array; owner: Int32Array } | null>(null);
  /** Labels and click places are worked out again only when the view or the data changed. */
  const lastView = useRef('');
  const dirty = useRef(true);
  const lastPaint = useRef(0);

  // Note positions on the unit sphere, and who links to whom.
  const model = useMemo(() => toSphere(nodes.map((n) => n.id), positions), [nodes, positions]);
  const around = useMemo(() => {
    const out: number[][] = nodes.map(() => []);
    for (const [a, b] of links) {
      if (a === b) continue;
      out[a]?.push(b);
      out[b]?.push(a);
    }
    return out;
  }, [nodes, links]);
  const byDegree = useMemo(() => nodes.map((_, i) => i).sort((a, b) => (nodes[b]?.degree ?? 0) - (nodes[a]?.degree ?? 0)), [nodes]);
  const data = useRef({ model, around, byDegree });
  data.current = { model, around, byDegree };

  /** The focus note's neighbours, best-linked first, at most FOCUS_MAX. */
  const neighboursOf = (i: number): number[] => {
    const all = data.current.around[i] ?? [];
    if (all.length <= FOCUS_MAX) return all;
    const ns = live.current.nodes;
    return [...all].sort((a, b) => (ns[b]?.degree ?? 0) - (ns[a]?.degree ?? 0)).slice(0, FOCUS_MAX);
  };

  // ---- buffers ----
  const buildNotes = useCallback(() => {
    const r = renderer.current;
    const c = colors.current;
    if (!r || !c) return;
    const { nodes: ns, links: ls, matches: m } = live.current;
    const lit = (i: number) => !m || m.has(ns[i]?.id ?? '');
    const cats = c.cats.map(toRgb);
    const muted = toRgb(c.muted);
    const dots = new Float32Array(ns.length * DOT_STRIDE);
    ns.forEach((node, i) => {
      const [x, y, z] = pointOf(data.current.model, i);
      const rgb = node.missing ? muted : (cats[node.color] ?? muted);
      dots.set(
        [x, y, z, rgb[0], rgb[1], rgb[2], lit(i) ? 1 : 0.14, diameterOf(node.degree) * SPRITE, node.missing ? 1 : 0, seedOf(node.id)],
        i * DOT_STRIDE,
      );
    });
    r.setDots('notes', dots);
    // Arcs: computed when the notes or links change, not on every search keystroke.
    const model = data.current.model;
    let geo = linkGeo.current;
    if (!geo || geo.model !== model || geo.links !== ls) {
      const arcs: Vec3[][] = [];
      const which: number[] = [];
      let vertices = 0;
      ls.forEach(([a, b], li) => {
        if (a === b) return;
        const pts = arc(pointOf(model, a), pointOf(model, b));
        arcs.push(pts);
        which.push(li);
        vertices += (pts.length - 1) * 2;
      });
      const lines = new Float32Array(vertices * LINE_STRIDE);
      const owner = new Int32Array(vertices);
      let v = 0;
      arcs.forEach((pts, n) => {
        for (let k = 0; k + 1 < pts.length; k++) {
          for (const p of [pts[k] as Vec3, pts[k + 1] as Vec3]) {
            lines.set([p[0], p[1], p[2], 0], v * LINE_STRIDE);
            owner[v] = which[n] ?? 0;
            v += 1;
          }
        }
      });
      geo = { model, links: ls, lines, owner };
      linkGeo.current = geo;
    }
    // Faint: the links are a web behind the notes, not the main thing (version B).
    const base = c.dark ? 0.2 : 0.18;
    for (let v = 0; v < geo.owner.length; v++) {
      const pair = ls[geo.owner[v] ?? 0];
      geo.lines[v * LINE_STRIDE + 3] = pair && lit(pair[0]) && lit(pair[1]) ? base : 0.03;
    }
    r.setLines('links', geo.lines);
    dirty.current = true;
  }, []);

  const buildFocus = useCallback(() => {
    const r = renderer.current;
    const c = colors.current;
    if (!r || !c) return;
    const { nodes: ns } = live.current;
    const { selIndex, focus } = focusOf(live.current.nodes, live.current.selected, hover.current);
    const pulse = toRgb(c.fx[3]);
    const muted = toRgb(c.muted);
    const dots: number[] = [];
    const lines: number[] = [];
    if (focus >= 0) {
      const from = pointOf(data.current.model, focus);
      for (const j of neighboursOf(focus)) {
        const to = pointOf(data.current.model, j);
        const pts = arc(from, to);
        for (let k = 0; k + 1 < pts.length; k++) {
          const p = pts[k] as Vec3;
          const q = pts[k + 1] as Vec3;
          lines.push(p[0], p[1], p[2], 0.5, q[0], q[1], q[2], 0.5);
        }
        const dot = Math.max(-1, Math.min(1, from[0] * to[0] + from[1] * to[1] + from[2] * to[2]));
        const count = Math.min(PULSE_MAX, Math.max(4, Math.ceil(Math.acos(dot) / 0.035)));
        arc(from, to, count).forEach((p, k) => {
          dots.push(p[0], p[1], p[2], pulse[0], pulse[1], pulse[2], 0.95, 4.2, 3, k / count);
        });
      }
    }
    const ring = (i: number, rgb: number[], alpha: number) => {
      const [x, y, z] = pointOf(data.current.model, i);
      const d = diameterOf(ns[i]?.degree ?? 0);
      dots.push(x, y, z, rgb[0] ?? 0, rgb[1] ?? 0, rgb[2] ?? 0, alpha, (d + 10) / 0.87, 2, 0);
    };
    if (selIndex >= 0) {
      // The open note stays bright while the others twinkle.
      const node = ns[selIndex];
      const [x, y, z] = pointOf(data.current.model, selIndex);
      const rgb = node && !node.missing ? toRgb(c.cats[node.color] ?? c.muted) : muted;
      dots.push(x, y, z, rgb[0], rgb[1], rgb[2], 1, diameterOf(node?.degree ?? 0) * SPRITE, node?.missing ? 1 : 0, -1);
      ring(selIndex, pulse, 1);
    }
    if (hover.current >= 0 && hover.current !== selIndex) ring(hover.current, muted, 0.7);
    r.setDots('focus', new Float32Array(dots));
    r.setLines('focus', new Float32Array(lines));
    dirty.current = true;
  }, []);

  // ---- one frame ----
  const paint = useCallback(() => {
    const r = renderer.current;
    const c = colors.current;
    const gl = glRef.current;
    const text = textRef.current;
    if (!r || !c || !gl || !text) return;
    const { w, h } = size.current;
    if (!w || !h) return;
    const still = reduced.current;
    const t = still ? STILL_T : clock.current;
    const intro = still ? 1 : 1 - (1 - Math.min(t / 1.8, 1)) ** 3;
    const grow = still ? 1 : 0.6 + 0.4 * (1 - (1 - Math.min(t / 1.4, 1)) ** 3);
    const mo = motion.current;
    const screen = graphScreen(w, h, mo.zoom);
    const turn = rotation(mo.yaw, mo.pitch);
    const logoTurn = rotation(-1.4 * (1 - intro) + Math.sin(t * 0.5) * 0.45 * intro, Math.sin(t * 0.37) * 0.08);
    const busy = live.current.selected !== null || live.current.matches !== null;
    const fadeTo = busy ? 0.35 : 1;
    logoFade.current = still ? fadeTo : logoFade.current + (fadeTo - logoFade.current) * 0.08;
    const k = (0.75 + 0.25 * intro) * LOGO_SCALE;
    const dpr = Math.min(window.devicePixelRatio || 1, w <= 760 ? 1.5 : 2);
    const frame: Frame = {
      t,
      turn,
      logo: logoTurn.map((v) => v * k),
      lift: 0.06 + 0.035 * Math.sin(t * 1.7) + (1 - intro) * 0.9,
      grow,
      screen,
      width: w,
      height: h,
      dpr,
      points: clamp(screen.scale / 610, 0.5, 1.6),
      notes: clamp(0.75 + (0.25 * screen.scale) / 610, 0.8, 1.5),
      logoAlpha: logoFade.current,
    };
    r.draw(frame);

    // Where each note landed, for clicks and labels: only when the view or the data changed
    // (the dust and the logo keep moving, the notes do not).
    const view = `${mo.yaw},${mo.pitch},${mo.zoom},${grow},${w},${h}`;
    if (view === lastView.current && !dirty.current) return;
    lastView.current = view;
    dirty.current = false;
    const ns = live.current.nodes;
    if (placed.current.length !== ns.length * 4) placed.current = new Float32Array(ns.length * 4);
    const out = placed.current;
    for (let i = 0; i < ns.length; i++) {
      const [x, y, z] = pointOf(data.current.model, i);
      const p = project(apply(turn, x * grow, y * grow, z * grow), screen);
      out[i * 4] = p.x;
      out[i * 4 + 1] = p.y;
      out[i * 4 + 2] = p.z;
      out[i * 4 + 3] = (diameterOf(ns[i]?.degree ?? 0) / 2) * frame.notes * p.k;
    }

    // Labels on a plain canvas above the WebGL one.
    if (text.width !== Math.round(w * dpr) || text.height !== Math.round(h * dpr)) {
      text.width = Math.round(w * dpr);
      text.height = Math.round(h * dpr);
    }
    const ctx = text.getContext('2d');
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const { selIndex, focus } = focusOf(live.current.nodes, live.current.selected, hover.current);
    const m = live.current.matches;
    const narrow = w < 560;
    const labels: Label[] = [];
    const used = new Set<number>();
    const add = (i: number, strong: boolean) => {
      if (i < 0 || used.has(i)) return;
      const z = out[i * 4 + 2] ?? 0;
      if (!strong && z > 0.05) return;
      used.add(i);
      labels.push({
        text: ns[i]?.title ?? '',
        x: out[i * 4] ?? 0,
        y: (out[i * 4 + 1] ?? 0) + (out[i * 4 + 3] ?? 0) + 14,
        strong,
        alpha: z < -0.15 ? 1 : 0.6,
      });
    };
    add(selIndex, true);
    add(hover.current, true);
    if (!narrow && focus >= 0) for (const j of neighboursOf(focus)) add(j, false);
    if (m && m.size <= 40) ns.forEach((n, i) => m.has(n.id) && add(i, false));
    const hub = Math.max(5, ns[data.current.byDegree[0] ?? -1]?.degree ?? 0) * 0.6;
    for (const i of data.current.byDegree) {
      const n = ns[i];
      if (!n) continue;
      const front = (out[i * 4 + 2] ?? 0) < (mo.zoom >= 1.8 ? -0.35 : -0.3);
      if (front && ((!narrow && n.degree >= hub) || mo.zoom >= 1.8)) add(i, false);
      if (labels.length > 120) break;
    }
    drawLabels(ctx, labels, c);
  }, []);

  const tick = useCallback(
    (now: number) => {
      loop.current = 0;
      const gone = last.current ? Math.max(0, now - last.current) / 1000 : 0;
      const dt = Math.min(0.05, gone);
      last.current = now;
      const mo = motion.current;
      // Nobody has touched it for a while: the scene slows down and rests; touched, it comes back.
      const calm = now - stirred.current > REST_MS;
      pace.current = clamp(pace.current + (calm ? -dt / REST_SLOW_S : dt / REST_WAKE_S), 0, 1);
      const speed = pace.current * pace.current * (3 - 2 * pace.current);
      clock.current += Math.min(0.25, gone) * speed;
      if (mo.tween) {
        const f = Math.min(1, (now - mo.tween.start) / mo.tween.ms);
        const e = easeInOut(f);
        mo.yaw = mo.tween.from[0] + (mo.tween.to[0] - mo.tween.from[0]) * e;
        mo.pitch = mo.tween.from[1] + (mo.tween.to[1] - mo.tween.from[1]) * e;
        mo.zoom = mo.tween.from[2] + (mo.tween.to[2] - mo.tween.from[2]) * e;
        if (f >= 1) mo.tween = null;
      } else if (!drag.current && (Math.abs(mo.vy) > 0.002 || Math.abs(mo.vp) > 0.002)) {
        mo.yaw += mo.vy * dt;
        mo.pitch = clamp(mo.pitch + mo.vp * dt, -1.5, 1.5);
        const decay = Math.exp(-dt * 3.5);
        mo.vy *= decay;
        mo.vp *= decay;
      }
      const spinning =
        !mo.tween &&
        !reduced.current &&
        !drag.current &&
        !inside.current &&
        Math.abs(mo.vy) <= 0.002 &&
        Math.abs(mo.vp) <= 0.002 &&
        live.current.selected === null &&
        live.current.matches === null &&
        now - touched.current > IDLE_MS;
      if (spinning) mo.yaw -= SPIN * dt * speed;
      const opening = !reduced.current && clock.current < 2;
      const resting = calm && pace.current === 0;
      const turning =
        opening || (spinning && !resting) || mo.tween !== null || drag.current !== null || Math.abs(mo.vy) > 0.002 || Math.abs(mo.vp) > 0.002;
      // Full speed while the sphere turns; once it stands still only the dust and the logo move,
      // at a calmer rate. A "reduce motion" screen draws only when asked.
      const due = turning || dirty.current || (!resting && now - lastPaint.current >= 1000 / CALM_FPS - 2);
      if (due && visible.current && !document.hidden) {
        paint();
        lastPaint.current = now;
      }
      const moving = (!reduced.current && !resting) || turning;
      if (moving && visible.current && !document.hidden) loop.current = requestAnimationFrame(tick);
    },
    [paint],
  );

  const kick = useCallback(() => {
    // Something changed (data, size, zoom, pointer): the next frame draws in full.
    dirty.current = true;
    if (!loop.current) {
      last.current = 0;
      loop.current = requestAnimationFrame(tick);
    }
  }, [tick]);

  /** The person is here: a resting scene starts to live again. */
  const wake = useCallback(() => {
    stirred.current = performance.now();
    if (!loop.current) {
      last.current = 0;
      loop.current = requestAnimationFrame(tick);
    }
  }, [tick]);

  const goTo = useCallback(
    (yaw: number, pitch: number, zoom: number) => {
      const mo = motion.current;
      mo.vy = 0;
      mo.vp = 0;
      // The short way round.
      const target = mo.yaw + Math.atan2(Math.sin(yaw - mo.yaw), Math.cos(yaw - mo.yaw));
      if (reduced.current) {
        mo.yaw = target;
        mo.pitch = pitch;
        mo.zoom = zoom;
        mo.tween = null;
      } else {
        mo.tween = { from: [mo.yaw, mo.pitch, mo.zoom], to: [target, pitch, zoom], start: performance.now(), ms: 750 };
      }
      touched.current = performance.now();
      wake();
      kick();
    },
    [kick, wake],
  );

  useImperativeHandle(
    ref,
    () => ({
      zoom: (factor) => {
        const mo = motion.current;
        goTo(mo.yaw, mo.pitch, clamp((mo.tween?.to[2] ?? mo.zoom) * factor, MIN_ZOOM, MAX_ZOOM));
      },
      fit: () => goTo(motion.current.yaw, 0, 1),
      reveal: (id) => {
        const i = live.current.nodes.findIndex((n) => n.id === id);
        if (i < 0) return;
        const [x, y, z] = pointOf(data.current.model, i);
        const a = frontAngles(x, y, z);
        goTo(a.yaw, clamp(a.pitch, -1.5, 1.5), motion.current.zoom);
      },
    }),
    [goTo],
  );

  // Start WebGL once; fall back to the flat graph when it cannot run.
  useEffect(() => {
    const canvas = glRef.current;
    if (!canvas) return;
    const r = createRenderer(canvas);
    if (!r) {
      live.current.onUnavailable();
      return;
    }
    renderer.current = r;
    reduced.current = prefersReducedMotion();
    clock.current = 0;
    pace.current = 1;
    colors.current = graphColors(canvas);
    r.setColors(colors.current);
    // No orbit rings round the notes (version B, 27/11/2026).
    r.setDecoration(decoration(window.innerWidth <= 760, undefined, 0.85, false));
    const measure = () => {
      size.current = { w: canvas.clientWidth, h: canvas.clientHeight };
      dirty.current = true;
    };
    measure();
    buildNotes();
    buildFocus();

    const resize = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => (measure(), kick()));
    resize?.observe(canvas);
    const onWindow = () => (measure(), kick());
    window.addEventListener('resize', onWindow);
    const seen =
      typeof IntersectionObserver === 'undefined'
        ? null
        : new IntersectionObserver((entries) => {
            visible.current = entries.some((e) => e.isIntersecting);
            if (!visible.current) return;
            wake();
            kick();
          });
    seen?.observe(canvas);
    const onShow = () => {
      if (document.hidden) return;
      wake();
      kick();
    };
    document.addEventListener('visibilitychange', onShow);
    const retheme = () => {
      dirty.current = true;
      colors.current = graphColors(canvas);
      r.setColors(colors.current);
      buildNotes();
      buildFocus();
      kick();
    };
    const theme = new MutationObserver(retheme);
    theme.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'data-palette', 'style', 'class'] });
    const scheme = window.matchMedia?.('(prefers-color-scheme: dark)');
    scheme?.addEventListener?.('change', retheme);
    const motionQuery = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    const onMotion = () => {
      reduced.current = prefersReducedMotion();
      kick();
    };
    motionQuery?.addEventListener?.('change', onMotion);
    const onLost = () => live.current.onUnavailable();
    canvas.addEventListener('webglcontextlost', onLost);
    wake();
    kick();
    return () => {
      if (loop.current) cancelAnimationFrame(loop.current);
      loop.current = 0;
      resize?.disconnect();
      window.removeEventListener('resize', onWindow);
      seen?.disconnect();
      document.removeEventListener('visibilitychange', onShow);
      theme.disconnect();
      scheme?.removeEventListener?.('change', retheme);
      motionQuery?.removeEventListener?.('change', onMotion);
      canvas.removeEventListener('webglcontextlost', onLost);
      r.destroy();
      renderer.current = null;
    };
  }, [buildFocus, buildNotes, kick, wake]);

  // New notes, links or search: new buffers.
  useEffect(() => {
    buildNotes();
    buildFocus();
    kick();
  }, [model, around, matches, buildNotes, buildFocus, kick]);

  useEffect(() => {
    buildFocus();
    kick();
  }, [selected, buildFocus, kick]);

  // A note opened or closed, a search: the logo steps back or returns, so the scene lives.
  useEffect(wake, [selected, matches, wake]);

  const hit = (clientX: number, clientY: number): number => {
    const canvas = glRef.current;
    if (!canvas) return -1;
    const box = canvas.getBoundingClientRect();
    const x = clientX - box.left;
    const y = clientY - box.top;
    const out = placed.current;
    let best = -1;
    let bestScore = Infinity;
    for (let i = 0; i * 4 < out.length; i++) {
      const r = (out[i * 4 + 3] ?? 0) + 6;
      const d = ((out[i * 4] ?? 0) - x) ** 2 + ((out[i * 4 + 1] ?? 0) - y) ** 2;
      if (d > r * r) continue;
      // A note at the front wins over one behind the sphere.
      const score = d + ((out[i * 4 + 2] ?? 0) > 0 ? 1e6 : 0);
      if (score < bestScore) {
        best = i;
        bestScore = score;
      }
    }
    return best;
  };

  function setHover(index: number, el: HTMLCanvasElement) {
    if (index === hover.current) return;
    hover.current = index;
    el.style.cursor = index >= 0 ? 'pointer' : 'grab';
    buildFocus();
    kick();
  }

  function onPointerDown(e: React.PointerEvent<HTMLCanvasElement>) {
    inside.current = true;
    touched.current = performance.now();
    wake();
    const mo = motion.current;
    mo.tween = null;
    mo.vy = 0;
    mo.vp = 0;
    drag.current = { index: hit(e.clientX, e.clientY), x: e.clientX, y: e.clientY, moved: false, at: performance.now() };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  }

  function onPointerMove(e: React.PointerEvent<HTMLCanvasElement>) {
    inside.current = true;
    wake();
    const d = drag.current;
    if (!d) {
      setHover(hit(e.clientX, e.clientY), e.currentTarget);
      return;
    }
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) < 4) return;
    if (!d.moved) {
      d.moved = true;
      e.currentTarget.style.cursor = 'grabbing';
    }
    const now = performance.now();
    const mo = motion.current;
    const radius = graphScreen(size.current.w, size.current.h, mo.zoom).radius;
    const dyaw = -dx / radius;
    const dpitch = -dy / radius;
    mo.yaw += dyaw;
    mo.pitch = clamp(mo.pitch + dpitch, -1.5, 1.5);
    const dt = Math.max(0.008, (now - d.at) / 1000);
    mo.vy = mo.vy * 0.5 + (dyaw / dt) * 0.5;
    mo.vp = mo.vp * 0.5 + (dpitch / dt) * 0.5;
    d.x = e.clientX;
    d.y = e.clientY;
    d.at = now;
    touched.current = now;
    kick();
  }

  function onPointerUp(e: React.PointerEvent<HTMLCanvasElement>) {
    const d = drag.current;
    drag.current = null;
    touched.current = performance.now();
    wake();
    e.currentTarget.style.cursor = hover.current >= 0 ? 'pointer' : 'grab';
    if (!d) return;
    const mo = motion.current;
    if (!d.moved) {
      mo.vy = 0;
      mo.vp = 0;
      const id = d.index >= 0 ? live.current.nodes[d.index]?.id : undefined;
      if (id) live.current.onSelect(id);
      return;
    }
    // A drag that ended some time ago (the pointer stopped) does not spin on.
    if (reduced.current || performance.now() - d.at > 120) {
      mo.vy = 0;
      mo.vp = 0;
    } else {
      mo.vy = clamp(mo.vy, -6, 6);
      mo.vp = clamp(mo.vp, -6, 6);
    }
    kick();
  }

  function onWheel(e: React.WheelEvent<HTMLCanvasElement>) {
    const mo = motion.current;
    mo.tween = null;
    mo.zoom = clamp(mo.zoom * Math.exp(-e.deltaY * 0.0015), MIN_ZOOM, MAX_ZOOM);
    touched.current = performance.now();
    wake();
    kick();
  }

  return (
    <>
      <canvas
        ref={glRef}
        className="sb-canvas sb-sphere"
        role="img"
        aria-label={label}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={() => (drag.current = null)}
        onPointerEnter={() => (inside.current = true)}
        onPointerLeave={(e) => {
          inside.current = false;
          if (!drag.current) setHover(-1, e.currentTarget);
        }}
        onWheel={onWheel}
      />
      <canvas ref={textRef} className="sb-canvas sb-labels" aria-hidden="true" />
    </>
  );
});
