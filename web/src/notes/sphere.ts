// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Geometry for the Second Brain graph in the Eve One sphere style. The look follows the owner's
// own effect "Eve One · quả cầu + logo lưới điểm 3D" v2.0.0 (Demo B v2, approved 27/11/2026):
// a sphere of dust points, two orbit rings and the E-Core logo as a 3D point lattice at the
// core. The logo outline is the Brand Kit V1.3 vector (06_SVG/EveOne_ECore_Symbol_TrueVector_Navy.svg)
// reduced to 32 + 10 corners, as in that effect.
// Pure functions only (no DOM, no WebGL) so the maths can be tested.
import type { Pos } from './layout';

export type Vec3 = [number, number, number];

/** E-Core outline: frame (f) and core (c), 216x225 art box, centred, y up, counter-clockwise. */
export const LOGO = {
  f: [
    6, 112.5, -9, 110.5, -94, 66.5, -102, 59.5, -107, 48.5, -107, -48.5, -103, -57.5, -96, -64.5, -83, -71.5, -10, -109.5, -2,
    -111.5, 7, -110.5, 14, -107.5, 107, -51.5, 105, -47.5, 86, -38.5, 66, -29.5, 59, -29.5, 7, -57.5, -1, -57.5, -98, -0.5, -90,
    6.5, 4, 59.5, 7, 58.5, 5, 53.5, 10, 50.5, 57, 30.5, 64, 30.5, 107, 52.5, 107, 55.5, 97, 62.5, 18, 107.5,
  ],
  c: [-34, -0.5, -32, -5.5, 9, -27.5, 14, -27.5, 24, -22.5, 56, -4.5, 59, -0.5, 56, 3.5, 16, 24.5, 6, 23.5],
} as const;

/** Point kinds of the decoration. Odd kinds above 2 belong to the floating core of the logo. */
export const KIND = {
  dust: 0,
  ring: 1,
  frame: 2,
  core: 3,
  face: 4,
  coreFace: 5,
  pillar: 6,
  corePillar: 7,
} as const;

/** Links run this far out from the centre: on the sphere, just above the dust (0.985). */
const ARC_LIFT = 1.01;

/** Camera distance: a point at depth z is drawn at (x, y) / (z + CAM); z < 0 is the front. */
export const CAM = 3.4;
/** Logo height relative to the sphere radius, and half its depth. */
const LOGO_UNIT = 0.84 / 225;
const LOGO_DEPTH = 0.08;

/** A number in [0, 1) from a note's id (FNV-1a), so each note twinkles at its own pace. */
export function seedOf(id: string): number {
  let h = 0x811c9dc5;
  for (let i = 0; i < id.length; i++) {
    h ^= id.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h / 4294967296;
}

/** Small seeded random source, so the same screen gets the same dust (and tests are stable). */
export function seeded(seed = 1): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

type Poly = readonly number[];

function seg(P: Poly, j: number): [number, number, number, number] {
  const n = P.length / 2;
  const b = (j + 1) % n;
  return [P[2 * j] ?? 0, P[2 * j + 1] ?? 0, P[2 * b] ?? 0, P[2 * b + 1] ?? 0];
}

function inside(P: Poly, x: number, y: number): boolean {
  const n = P.length / 2;
  let inn = false;
  for (let j = 0, m = n - 1; j < n; m = j++) {
    const xi = P[2 * j] ?? 0;
    const yi = P[2 * j + 1] ?? 0;
    const xm = P[2 * m] ?? 0;
    const ym = P[2 * m + 1] ?? 0;
    if (yi > y !== ym > y && x < ((xm - xi) * (y - yi)) / (ym - yi) + xi) inn = !inn;
  }
  return inn;
}

function edgeDistance(P: Poly, x: number, y: number): number {
  let best = Infinity;
  for (let j = 0; j < P.length / 2; j++) {
    const [x0, y0, x1, y1] = seg(P, j);
    const dx = x1 - x0;
    const dy = y1 - y0;
    const l2 = dx * dx + dy * dy || 1;
    const f = Math.max(0, Math.min(1, ((x - x0) * dx + (y - y0) * dy) / l2));
    const ex = x0 + dx * f - x;
    const ey = y0 + dy * f - y;
    best = Math.min(best, ex * ex + ey * ey);
  }
  return Math.sqrt(best);
}

/** Records of 5 numbers: x, y, z, kind, s (s = place along the outline for the pulse, else a seed). */
export interface Decoration {
  points: Float32Array;
  /** The first `sphere` records are dust and rings; the rest is the logo. */
  sphere: number;
  count: number;
}

/**
 * Dust on the sphere (Fibonacci spiral), two tilted rings and the logo lattice. ``small`` uses
 * fewer points for phones. ``dust`` scales the dust count (the graph keeps it lighter than the
 * hero so the notes stand out); ``rings`` false leaves the two orbit rings out (the graph since
 * 27/11 version B).
 */
export function decoration(small: boolean, rand: () => number = seeded(7), dust = 1, rings = true): Decoration {
  const pts: number[] = [];
  const n = Math.round((small ? 1100 : 1800) * dust);
  for (let i = 0; i < n; i++) {
    const y = 1 - (2 * (i + 0.5)) / n;
    const r = Math.sqrt(1 - y * y);
    const th = i * 2.39996;
    pts.push(Math.cos(th) * r * 0.985, y * 0.985, Math.sin(th) * r * 0.985, KIND.dust, rand());
  }
  const ring = (R: number, count: number, tx: number, tz: number, dir: number) => {
    for (let j = 0; j < count; j++) {
      const a = (j / count) * Math.PI * 2;
      const x = Math.cos(a) * R;
      const z = Math.sin(a) * R;
      const y1 = -z * Math.sin(tx);
      const z1 = z * Math.cos(tx);
      pts.push(x * Math.cos(tz) - y1 * Math.sin(tz), x * Math.sin(tz) + y1 * Math.cos(tz), z1, KIND.ring, dir);
    }
  };
  if (rings) {
    ring(1.45, small ? 220 : 320, 1.25, 0.35, 1);
    ring(1.8, small ? 260 : 380, 1.05, -0.5, 0);
  }
  const sphere = pts.length / 5;
  for (const p of logoPoints(small, rand)) pts.push(p.x * LOGO_UNIT, p.y * LOGO_UNIT, p.z * LOGO_DEPTH, p.kind, p.s);
  return { points: new Float32Array(pts), sphere, count: pts.length / 5 };
}

export interface LogoPoint {
  /** Art units (the logo is 225 high). */
  x: number;
  y: number;
  /** -1 back face, 1 front face, in between for the corner pillars. */
  z: number;
  kind: number;
  s: number;
}

/** The E-Core logo as points: outlines on both faces, the diamond lattice inside, corner pillars. */
export function logoPoints(small: boolean, rand: () => number = seeded(11)): LogoPoint[] {
  const out: LogoPoint[] = [];
  const step = small ? 4.5 : 3.2;
  const spacing = small ? 14 : 11;
  const outline = (P: Poly, kind: number) => {
    const n = P.length / 2;
    const len = [0];
    let L = 0;
    for (let j = 0; j < n; j++) {
      const [x0, y0, x1, y1] = seg(P, j);
      L += Math.hypot(x1 - x0, y1 - y0);
      len.push(L);
    }
    for (const z of [-1, 1]) {
      for (let j = 0; j < n; j++) {
        const [x0, y0, x1, y1] = seg(P, j);
        const start = len[j] ?? 0;
        const sl = (len[j + 1] ?? 0) - start;
        const m = Math.max(1, Math.round(sl / step));
        for (let q = 0; q < m; q++) {
          const f = q / m;
          out.push({ x: x0 + (x1 - x0) * f, y: y0 + (y1 - y0) * f, z, kind, s: (start + sl * f) / L });
        }
      }
    }
  };
  // Diamond lattice aligned with the logo's 27-degree edges.
  const lattice = (P: Poly, kind: number, sp: number) => {
    const ux = Math.cos(0.478) * sp;
    const uy = Math.sin(0.478) * sp;
    for (let a = -40; a <= 40; a++) {
      for (let b = -40; b <= 40; b++) {
        const x = (a + b) * ux;
        const y = (a - b) * uy;
        if (Math.abs(x) < 112 && Math.abs(y) < 116 && inside(P, x, y) && edgeDistance(P, x, y) > sp * 0.5) {
          out.push({ x, y, z: -1, kind, s: rand() }, { x, y, z: 1, kind, s: rand() });
        }
      }
    }
  };
  const pillars = (P: Poly, kind: number) => {
    const n = P.length / 2;
    for (let j = 0; j < n; j++) {
      const A = seg(P, (j + n - 1) % n);
      const B = seg(P, j);
      const t1 = Math.atan2(A[3] - A[1], A[2] - A[0]);
      const t2 = Math.atan2(B[3] - B[1], B[2] - B[0]);
      const d = Math.abs(((t2 - t1 + 3 * Math.PI) % (2 * Math.PI)) - Math.PI);
      if (d > 0.45) for (let z = 1; z < 5; z++) out.push({ x: B[0], y: B[1], z: -1 + z * 0.4, kind, s: rand() });
    }
  };
  outline(LOGO.f, KIND.frame);
  outline(LOGO.c, KIND.core);
  lattice(LOGO.f, KIND.face, spacing);
  lattice(LOGO.c, KIND.coreFace, spacing * 0.8);
  pillars(LOGO.f, KIND.pillar);
  pillars(LOGO.c, KIND.corePillar);
  return out;
}

/**
 * Put the notes on the sphere. The flat layout (which keeps linked notes close) is wrapped onto
 * the sphere with an equal-area projection: the middle of the picture faces the viewer and the
 * edge goes round to the back, so clusters stay together and the dots stay evenly spread.
 * ``reach`` is how far round the back the edge goes (pi would close the sphere).
 */
export function toSphere(ids: readonly string[], positions: ReadonlyMap<string, Pos>, reach = Math.PI * 0.8): Float32Array {
  const out = new Float32Array(ids.length * 3);
  let cx = 0;
  let cy = 0;
  let n = 0;
  // A position that is not a finite number counts as no position.
  const at = (id: string) => {
    const p = positions.get(id);
    return p && Number.isFinite(p.x) && Number.isFinite(p.y) ? p : undefined;
  };
  for (const id of ids) {
    const p = at(id);
    if (!p) continue;
    cx += p.x;
    cy += p.y;
    n += 1;
  }
  if (n) {
    cx /= n;
    cy /= n;
  }
  // The 98th percentile distance, so one far-away note does not squeeze all the others.
  const dist = ids.map((id) => {
    const p = at(id);
    return p ? Math.hypot(p.x - cx, p.y - cy) : 0;
  });
  const sorted = [...dist].sort((a, b) => a - b);
  const rmax = Math.max(1e-6, sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.98))] ?? 0);
  const half = Math.sin(reach / 2);
  ids.forEach((id, i) => {
    const p = at(id);
    let x = 0;
    let y = 0;
    let z = -1;
    if (p && rmax > 1e-6) {
      const r = Math.min(1, (dist[i] ?? 0) / rmax);
      const phi = 2 * Math.asin(Math.min(1, r * half));
      const th = Math.atan2(p.y - cy, p.x - cx);
      x = Math.sin(phi) * Math.cos(th);
      // Screen y goes down, the sphere's y goes up.
      y = -Math.sin(phi) * Math.sin(th);
      z = -Math.cos(phi);
    }
    out[i * 3] = x;
    out[i * 3 + 1] = y;
    out[i * 3 + 2] = z;
  });
  return out;
}

/** Row-major 3x3 rotation: first ``yaw`` round the vertical axis, then ``pitch`` round the horizontal one. */
export function rotation(yaw: number, pitch: number): number[] {
  const cy = Math.cos(yaw);
  const sy = Math.sin(yaw);
  const cb = Math.cos(pitch);
  const sb = Math.sin(pitch);
  return [cy, 0, sy, sb * sy, cb, -sb * cy, -cb * sy, sb, cb * cy];
}

/** The same matrix in the column order WebGL expects. */
export function columns(m: readonly number[]): Float32Array {
  return new Float32Array([m[0] ?? 0, m[3] ?? 0, m[6] ?? 0, m[1] ?? 0, m[4] ?? 0, m[7] ?? 0, m[2] ?? 0, m[5] ?? 0, m[8] ?? 0]);
}

export function apply(m: readonly number[], x: number, y: number, z: number): Vec3 {
  return [
    (m[0] ?? 0) * x + (m[1] ?? 0) * y + (m[2] ?? 0) * z,
    (m[3] ?? 0) * x + (m[4] ?? 0) * y + (m[5] ?? 0) * z,
    (m[6] ?? 0) * x + (m[7] ?? 0) * y + (m[8] ?? 0) * z,
  ];
}

/** Yaw and pitch that turn the point (x, y, z) to the front (0, 0, -1). */
export function frontAngles(x: number, y: number, z: number): { yaw: number; pitch: number } {
  return { yaw: Math.atan2(x, -z), pitch: Math.atan2(-y, Math.hypot(x, z)) };
}

/** Screen placement: centre (cx, cy) in CSS pixels and ``scale`` pixels per unit at the camera. */
export interface Screen {
  cx: number;
  cy: number;
  scale: number;
}

/** CSS-pixel position of a turned point, its depth, and how much nearer points are drawn larger. */
export function project(q: Vec3, s: Screen): { x: number; y: number; z: number; k: number } {
  const zc = q[2] + CAM;
  return { x: s.cx + (q[0] / zc) * s.scale, y: s.cy - (q[1] / zc) * s.scale, z: q[2], k: CAM / zc };
}

/** Radius in pixels of the sphere's outline as seen by the camera. */
export function outlineRadius(scale: number): number {
  return Math.tan(Math.asin(1 / CAM)) * scale;
}

/** The pixels-per-unit that make the sphere's outline ``radius`` pixels wide. */
export function scaleFor(radius: number): number {
  return radius / Math.tan(Math.asin(1 / CAM));
}

/**
 * Where the graph's sphere sits in a w x h box: under the search box and the view buttons (they
 * float over the top), clear of the zoom buttons, at ``zoom`` times the fitted size.
 */
export function graphScreen(w: number, h: number, zoom: number): Screen & { radius: number } {
  const top = w < 560 ? 130 : 96;
  const avail = Math.max(140, h - top - 28);
  const radius = Math.max(60, Math.min(w * 0.4, avail * 0.44));
  return { cx: w / 2, cy: top + avail / 2, scale: scaleFor(radius) * zoom, radius: radius * zoom };
}

/**
 * Points of a link drawn along the sphere: the great circle from a to b (the shortest way round),
 * fine enough to look like one smooth curve, just above the dust. ``steps`` + 1 points, a first,
 * b last.
 */
export function arc(a: Vec3, b: Vec3, steps?: number): Vec3[] {
  const dot = Math.max(-1, Math.min(1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2]));
  const angle = Math.acos(dot);
  const n = steps ?? Math.max(4, Math.min(64, Math.ceil(angle / 0.035)));
  const out: Vec3[] = [];
  const sin = Math.sin(angle);
  for (let i = 0; i <= n; i++) {
    const t = i / n;
    let x: number;
    let y: number;
    let z: number;
    if (sin < 1e-4) {
      // Same place, or opposite sides (any great circle will do): plain blend, then back onto the sphere.
      x = a[0] + (b[0] - a[0]) * t;
      y = a[1] + (b[1] - a[1]) * t + (angle > 3 ? Math.sin(Math.PI * t) : 0);
      z = a[2] + (b[2] - a[2]) * t;
      const l = Math.hypot(x, y, z) || 1;
      x /= l;
      y /= l;
      z /= l;
    } else {
      const wa = Math.sin((1 - t) * angle) / sin;
      const wb = Math.sin(t * angle) / sin;
      x = a[0] * wa + b[0] * wb;
      y = a[1] * wa + b[1] * wb;
      z = a[2] * wa + b[2] * wb;
    }
    out.push([x * ARC_LIFT, y * ARC_LIFT, z * ARC_LIFT]);
  }
  return out;
}

function smooth(a: number, b: number, x: number): number {
  const k = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return k * k * (3 - 2 * k);
}

/** How lit the logo's outline is at place ``s`` (0..1 along it) at time ``t``: two short lights run
 * round it, half a turn apart, as on the sphere (v0.1.19 keeps it on the flat graph too). */
export function outlineLight(s: number, t: number): number {
  const h = t * 0.16;
  const part = (x: number) => 1 - smooth(0, 0.1, x - Math.floor(x));
  return Math.min(1, part(h - s) + part(h + 0.5 - s));
}
