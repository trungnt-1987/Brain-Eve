// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Eve's own mascots for assistants (v0.1.4): two sets of eight drawn shapes (small animals and
// robots), ten colour palettes and three expressions, on a round tinted tile. Drawn from
// scratch for Eve; nothing is taken from ma_nguon-mau.

export interface MascotSpec {
  set: number;
  shape: number;
  pal: number;
  eye: number;
}

interface Colors {
  b: string;
  l: string;
  d: string;
  p: string;
  g: string;
  s: string;
}

interface Shape {
  name: string;
  draw: (c: Colors, eye: number) => string;
}

/* Eve mascots v2: two own sets (animals, robots) on a round tinted tile */
const hx = (h: string): number[] =>
  [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const mix = (a: string, b: string, t: number): string => {
  const A = hx(a);
  const B = hx(b);
  return (
    "#" +
    A.map((v, i) =>
      Math.round(v * (1 - t) + (B[i] ?? 0) * t)
        .toString(16)
        .padStart(2, "0"),
    ).join("")
  );
};
function eyes(
  x1: number,
  x2: number,
  y: number,
  r: number,
  ex: number,
  col: string,
  hl: number,
): string {
  const dot = (x: number): string =>
    `<circle cx="${x}" cy="${y}" r="${r}" fill="${col}"/>` +
    (hl
      ? `<circle cx="${x + r * 0.38}" cy="${y - r * 0.38}" r="${r * 0.34}" fill="#fff"/>`
      : "");
  const arc = (x: number): string =>
    `<path d="M${x - r * 1.25} ${y + r * 0.5}Q${x} ${y - r * 1.7} ${x + r * 1.25} ${y + r * 0.5}" fill="none" stroke="${col}" stroke-width="${r * 0.8}" stroke-linecap="round"/>`;
  const wink = (x: number): string =>
    `<path d="M${x - r * 1.2} ${y - r * 0.2}Q${x} ${y + r * 1.5} ${x + r * 1.2} ${y - r * 0.2}" fill="none" stroke="${col}" stroke-width="${r * 0.8}" stroke-linecap="round"/>`;
  return ex === 0
    ? dot(x1) + dot(x2)
    : ex === 1
      ? arc(x1) + arc(x2)
      : dot(x1) + wink(x2);
}
const smile = (x: number, y: number, w: number, col: string, sw = 2): string =>
  `<path d="M${x - w} ${y}Q${x} ${y + w * 0.9} ${x + w} ${y}" fill="none" stroke="${col}" stroke-width="${sw}" stroke-linecap="round"/>`;
const K = "#1f2433";
const ANIMALS: Shape[] = [
  {
    name: "Mèo",
    draw: (C: Colors, ex: number): string => {
      const { b, l, d, p } = C;
      return `<path d="M12 31 13 8 29 19z" fill="${b}" stroke="${b}" stroke-width="3" stroke-linejoin="round"/><path d="M52 31 51 8 35 19z" fill="${b}" stroke="${b}" stroke-width="3" stroke-linejoin="round"/><path d="M17 25l.6-10 7 5.2zM47 25l-.6-10-7 5.2z" fill="${p}"/><ellipse cx="32" cy="38" rx="21" ry="18" fill="${b}"/><ellipse cx="32" cy="45" rx="11" ry="7.5" fill="${l}"/>${eyes(23, 41, 35, 2.7, ex, K, 1)}<path d="M29.6 40.6h4.8L32 43.4z" fill="${p}"/><path d="M32 43.4q-2.6 3.2-5.4.8M32 43.4q2.6 3.2 5.4.8" fill="none" stroke="${K}" stroke-width="1.7" stroke-linecap="round"/><path d="M9 38l8 1.5M9 44l8-2M55 38l-8 1.5M55 44l-8-2" stroke="${d}" stroke-width="1.3" stroke-linecap="round" opacity=".55"/>`;
    },
  },
  {
    name: "Gấu",
    draw: (C: Colors, ex: number): string => {
      const { b, l, p } = C;
      return `<circle cx="16" cy="19" r="8.5" fill="${b}"/><circle cx="16" cy="19" r="4.2" fill="${l}"/><circle cx="48" cy="19" r="8.5" fill="${b}"/><circle cx="48" cy="19" r="4.2" fill="${l}"/><ellipse cx="32" cy="38" rx="21" ry="19" fill="${b}"/><ellipse cx="32" cy="45" rx="10" ry="7.6" fill="${l}"/>${eyes(23, 41, 34, 2.6, ex, K, 1)}<ellipse cx="32" cy="41.2" rx="3.6" ry="2.6" fill="${K}"/><path d="M32 43.6v2.2q-2.6 2.6-4.8 0M32 45.8q2.6 2.6 4.8 0" fill="none" stroke="${K}" stroke-width="1.7" stroke-linecap="round"/><circle cx="17" cy="42" r="3" fill="${p}" opacity=".5"/><circle cx="47" cy="42" r="3" fill="${p}" opacity=".5"/>`;
    },
  },
  {
    name: "Thỏ",
    draw: (C: Colors, ex: number): string => {
      const { b, l, d, p } = C;
      return `<g transform="rotate(-9 23 30)"><ellipse cx="23" cy="15" rx="6" ry="14" fill="${b}"/><ellipse cx="23" cy="16" rx="2.8" ry="9.5" fill="${p}"/></g><g transform="rotate(9 41 30)"><ellipse cx="41" cy="15" rx="6" ry="14" fill="${b}"/><ellipse cx="41" cy="16" rx="2.8" ry="9.5" fill="${p}"/></g><ellipse cx="32" cy="42" rx="21" ry="17" fill="${b}"/><ellipse cx="32" cy="47" rx="10" ry="7" fill="${l}"/>${eyes(23.5, 40.5, 39, 2.6, ex, K, 1)}<ellipse cx="32" cy="43.4" rx="2.3" ry="1.7" fill="${d}"/><path d="M32 45.2q-2.4 3-4.8 0M32 45.2q2.4 3 4.8 0" fill="none" stroke="${K}" stroke-width="1.6" stroke-linecap="round"/><rect x="30" y="47" width="4" height="4.6" rx="1.2" fill="#fff" stroke="${d}" stroke-width=".8"/><circle cx="16" cy="46" r="3" fill="${p}" opacity=".5"/><circle cx="48" cy="46" r="3" fill="${p}" opacity=".5"/>`;
    },
  },
  {
    name: "Cáo",
    draw: (C: Colors, ex: number): string => {
      const { b, l, d } = C;
      return `<path d="M10 32 11 7 29 20z" fill="${b}" stroke="${b}" stroke-width="3" stroke-linejoin="round"/><path d="M54 32 53 7 35 20z" fill="${b}" stroke="${b}" stroke-width="3" stroke-linejoin="round"/><path d="M15 25l.8-11 7.5 6zM49 25l-.8-11-7.5 6z" fill="${d}"/><path d="M9 33Q32 21 55 33Q53 47 32 58Q11 47 9 33z" fill="${b}"/><path d="M32 58Q16 49 14 38Q25 46 32 46Q39 46 50 38Q48 49 32 58z" fill="${l}"/>${eyes(22.5, 41.5, 37, 2.6, ex, K, 1)}<ellipse cx="32" cy="55.2" rx="3" ry="2.3" fill="${K}"/>`;
    },
  },
  {
    name: "Cú",
    draw: (C: Colors, ex: number): string => {
      const { b, l, d } = C;
      return `<path d="M13 22 10 8 25 15z" fill="${b}" stroke="${b}" stroke-width="3" stroke-linejoin="round"/><path d="M51 22 54 8 39 15z" fill="${b}" stroke="${b}" stroke-width="3" stroke-linejoin="round"/><ellipse cx="32" cy="37" rx="21" ry="21" fill="${b}"/><ellipse cx="32" cy="46" rx="12" ry="10.5" fill="${l}"/><circle cx="23.5" cy="31" r="9" fill="#fff" stroke="${d}" stroke-width="2"/><circle cx="40.5" cy="31" r="9" fill="#fff" stroke="${d}" stroke-width="2"/>${eyes(23.5, 40.5, 31, 3.6, ex, K, 1)}<path d="M29 37.5h6L32 43.5z" fill="#f2a33a"/><path d="M26 46q2 2 4 0M30 49q2 2 4 0M34 46q2 2 4 0" fill="none" stroke="${d}" stroke-width="1.2" opacity=".6" stroke-linecap="round"/>`;
    },
  },
  {
    name: "Cánh cụt",
    draw: (C: Colors, ex: number): string => {
      const { d, p } = C;
      const dk = mix(d, "#0b1020", 0.35);
      return `<ellipse cx="13" cy="42" rx="4.5" ry="11" fill="${dk}" transform="rotate(12 13 42)"/><ellipse cx="51" cy="42" rx="4.5" ry="11" fill="${dk}" transform="rotate(-12 51 42)"/><ellipse cx="32" cy="36" rx="19" ry="23" fill="${dk}"/><ellipse cx="32" cy="43" rx="12.5" ry="16" fill="#fff"/><ellipse cx="25" cy="58" rx="5.5" ry="2.6" fill="#f2a33a"/><ellipse cx="39" cy="58" rx="5.5" ry="2.6" fill="#f2a33a"/><circle cx="25.5" cy="30" r="5.4" fill="#fff"/><circle cx="38.5" cy="30" r="5.4" fill="#fff"/>${eyes(25.5, 38.5, 30, 2.5, ex, K, 0)}<path d="M28 35.4h8L32 41z" fill="#f2a33a"/><circle cx="20" cy="37" r="2.8" fill="${p}" opacity=".7"/><circle cx="44" cy="37" r="2.8" fill="${p}" opacity=".7"/>`;
    },
  },
  {
    name: "Ếch",
    draw: (C: Colors, ex: number): string => {
      const { b, d, p } = C;
      return `<ellipse cx="32" cy="42" rx="25" ry="17" fill="${b}"/><circle cx="20" cy="24" r="10" fill="${b}"/><circle cx="44" cy="24" r="10" fill="${b}"/><circle cx="20" cy="24" r="6.6" fill="#fff"/><circle cx="44" cy="24" r="6.6" fill="#fff"/>${eyes(20, 44, 24, 3.3, ex, K, 1)}<path d="M17 46Q32 57 47 46" fill="none" stroke="${d}" stroke-width="2.4" stroke-linecap="round"/><circle cx="27.5" cy="38.5" r="1.1" fill="${d}"/><circle cx="36.5" cy="38.5" r="1.1" fill="${d}"/><circle cx="14" cy="45" r="3.2" fill="${p}" opacity=".55"/><circle cx="50" cy="45" r="3.2" fill="${p}" opacity=".55"/>`;
    },
  },
  {
    name: "Chó Shiba",
    draw: (C: Colors, ex: number): string => {
      const { b, l, d, p } = C;
      return `<path d="M9 14 26 17 15 36z" fill="${d}" stroke="${d}" stroke-width="3" stroke-linejoin="round"/><path d="M55 14 38 17 49 36z" fill="${d}" stroke="${d}" stroke-width="3" stroke-linejoin="round"/><ellipse cx="32" cy="39" rx="22" ry="18.5" fill="${b}"/><path d="M32 31Q19 31 17 42Q21 56 32 56Q43 56 47 42Q45 31 32 31z" fill="${l}"/><circle cx="23" cy="29.5" r="2.2" fill="${l}"/><circle cx="41" cy="29.5" r="2.2" fill="${l}"/>${eyes(23.5, 40.5, 37, 2.6, ex, K, 1)}<ellipse cx="32" cy="43" rx="3.4" ry="2.5" fill="${K}"/><path d="M32 45.4v2.4q-3 2.6-5.4 0M32 47.8q3 2.6 5.4 0" fill="none" stroke="${K}" stroke-width="1.7" stroke-linecap="round"/><ellipse cx="32" cy="51.6" rx="2.6" ry="2" fill="${p}"/>`;
    },
  },
];
const ROBOTS: Shape[] = [
  {
    name: "Bot vuông",
    draw: (C: Colors, ex: number): string => {
      const { b, l, d, g, s } = C;
      return `<path d="M32 15V8" stroke="${d}" stroke-width="2.4" stroke-linecap="round"/><circle cx="32" cy="7" r="3.4" fill="${b}"/><rect x="7" y="29" width="6" height="14" rx="3" fill="${b}"/><rect x="51" y="29" width="6" height="14" rx="3" fill="${b}"/><rect x="11" y="15" width="42" height="39" rx="12" fill="${l}" stroke="${b}" stroke-width="2.6"/><rect x="16" y="22" width="32" height="24" rx="8" fill="${s}"/>${eyes(25, 39, 33, 3.4, ex, g, 0)}${smile(32, 38.5, 4, g, 2)}<circle cx="25" cy="50" r="1.5" fill="${b}"/><circle cx="32" cy="50" r="1.5" fill="${b}"/><circle cx="39" cy="50" r="1.5" fill="${b}"/>`;
    },
  },
  {
    name: "Bot tròn",
    draw: (C: Colors, ex: number): string => {
      const { b, l, d, g, s } = C;
      return `<path d="M32 14V8" stroke="${d}" stroke-width="2.4" stroke-linecap="round"/><circle cx="32" cy="7" r="3.4" fill="${b}"/><circle cx="32" cy="36" r="22" fill="${l}" stroke="${b}" stroke-width="2.6"/><ellipse cx="32" cy="36" rx="16" ry="13" fill="${s}"/>${eyes(25.5, 38.5, 34, 3.4, ex, g, 0)}${smile(32, 40, 4, g, 2)}<circle cx="13" cy="36" r="2.6" fill="${b}"/><circle cx="51" cy="36" r="2.6" fill="${b}"/>`;
    },
  },
  {
    name: "Màn hình",
    draw: (C: Colors, ex: number): string => {
      const { b, l, g, s } = C;
      return `<rect x="7" y="10" width="50" height="37" rx="7" fill="${b}"/><rect x="12" y="15" width="40" height="27" rx="4" fill="${s}"/>${eyes(24, 40, 26, 3.6, ex, g, 0)}${smile(32, 33.5, 4.4, g, 2.1)}<path d="M32 47v7M22 56h20" stroke="${b}" stroke-width="4" stroke-linecap="round"/><circle cx="48.5" cy="44.2" r="1.3" fill="${l}"/>`;
    },
  },
  {
    name: "Tai nghe",
    draw: (C: Colors, ex: number): string => {
      const { b, l, g, s } = C;
      return `<circle cx="32" cy="37" r="19" fill="${l}" stroke="${b}" stroke-width="2.4"/><ellipse cx="32" cy="38" rx="13" ry="10.5" fill="${s}"/>${eyes(26.5, 37.5, 36, 2.8, ex, g, 0)}${smile(32, 41.5, 3.4, g, 1.8)}<path d="M10 37a22 22 0 0 1 44 0" fill="none" stroke="${b}" stroke-width="4.2" stroke-linecap="round"/><rect x="5.5" y="32" width="9" height="15" rx="4.5" fill="${b}"/><rect x="49.5" y="32" width="9" height="15" rx="4.5" fill="${b}"/><path d="M10 47q1 8 12 9" fill="none" stroke="${b}" stroke-width="2.2" stroke-linecap="round"/><circle cx="24" cy="56.2" r="2.4" fill="${b}"/>`;
    },
  },
  {
    name: "Một mắt",
    draw: (C: Colors, ex: number): string => {
      const { b, l, d, g, s } = C;
      const eye =
        ex === 1
          ? `<path d="M23 36Q32 24 41 36" fill="none" stroke="${g}" stroke-width="3.6" stroke-linecap="round"/>`
          : ex === 2
            ? `<circle cx="36" cy="35" r="6.4" fill="${g}"/><circle cx="37.6" cy="33.4" r="2.2" fill="#fff"/>`
            : `<circle cx="32" cy="35" r="6.6" fill="${g}"/><circle cx="34" cy="33" r="2.3" fill="#fff"/>`;
      return `<path d="M32 17V9M28 9h8" stroke="${d}" stroke-width="2.4" stroke-linecap="round"/><rect x="10" y="17" width="44" height="38" rx="15" fill="${l}" stroke="${b}" stroke-width="2.6"/><circle cx="32" cy="35" r="13" fill="${s}"/>${eye}<path d="M26 48.5h12" stroke="${b}" stroke-width="2.4" stroke-linecap="round"/><circle cx="16.5" cy="30" r="1.6" fill="${b}"/><circle cx="47.5" cy="30" r="1.6" fill="${b}"/>`;
    },
  },
  {
    name: "Mèo máy",
    draw: (C: Colors, ex: number): string => {
      const { b, l, g, s } = C;
      return `<path d="M12 27 14 8 29 19z" fill="${b}" stroke="${b}" stroke-width="3" stroke-linejoin="round"/><path d="M52 27 50 8 35 19z" fill="${b}" stroke="${b}" stroke-width="3" stroke-linejoin="round"/><path d="M17.5 22l.8-8 6 4.6zM46.5 22l-.8-8-6 4.6z" fill="${l}"/><rect x="9" y="17" width="46" height="37" rx="15" fill="${l}" stroke="${b}" stroke-width="2.6"/><ellipse cx="32" cy="37" rx="17" ry="13" fill="${s}"/>${eyes(24.5, 39.5, 35, 3.3, ex, g, 0)}<path d="M30.2 40.4h3.6L32 42.4z" fill="${g}"/><path d="M32 42.4q-2 2.4-4.2.6M32 42.4q2 2.4 4.2.6" fill="none" stroke="${g}" stroke-width="1.4" stroke-linecap="round"/>`;
    },
  },
  {
    name: "Đeo kính",
    draw: (C: Colors, ex: number): string => {
      const { b, l, d, s } = C;
      return `<path d="M32 16V9" stroke="${d}" stroke-width="2.4" stroke-linecap="round"/><circle cx="32" cy="8" r="3.4" fill="${b}"/><rect x="9" y="16" width="46" height="40" rx="14" fill="${l}" stroke="${b}" stroke-width="2.6"/><circle cx="23.5" cy="33" r="8.6" fill="#fff" stroke="${s}" stroke-width="2.6"/><circle cx="40.5" cy="33" r="8.6" fill="#fff" stroke="${s}" stroke-width="2.6"/><path d="M32.1 33h-.2" stroke="${s}" stroke-width="2.6"/>${eyes(23.5, 40.5, 33, 3.1, ex, K, 1)}<path d="M9 31h6M49 31h6" stroke="${s}" stroke-width="2.4" stroke-linecap="round"/>${smile(32, 46, 4.6, s, 2.2)}`;
    },
  },
  {
    name: "Bóng đèn",
    draw: (C: Colors, ex: number): string => {
      const { b, l, d } = C;
      return `<path d="M32 5C19.5 5 12 14.5 12 25c0 7 3.6 11.4 8 15.4V46h24v-5.6C48.4 36.4 52 32 52 25 52 14.5 44.5 5 32 5z" fill="${mix(l, "#fff8d6", 0.45)}" stroke="${b}" stroke-width="2.6" stroke-linejoin="round"/><path d="M27 41q2.5-6 5-1.5t5-1.5" fill="none" stroke="${d}" stroke-width="1.6" stroke-linecap="round" opacity=".55"/><rect x="21" y="47.5" width="22" height="5.5" rx="2.7" fill="${b}"/><rect x="25" y="54" width="14" height="4.5" rx="2.2" fill="${b}"/>${eyes(25.5, 38.5, 25, 2.8, ex, K, 1)}${smile(32, 31, 4, K, 2)}<circle cx="19" cy="31" r="2.8" fill="${d}" opacity=".25"/><circle cx="45" cy="31" r="2.8" fill="${d}" opacity=".25"/>`;
    },
  },
];
export const MASCOT_SETS: { name: string; shapes: Shape[] }[] = [
  { name: "Thú nhỏ", shapes: ANIMALS },
  { name: "Robot", shapes: ROBOTS },
];
export const MASCOT_PALETTES: { c1: string; c2: string; name: string }[] = [
  { c1: "#2f7cf6", c2: "#76b4ff", name: "Xanh dương" },
  { c1: "#12a594", c2: "#5fdcc9", name: "Xanh ngọc" },
  { c1: "#e5484d", c2: "#ff9a8f", name: "Đỏ san hô" },
  { c1: "#f0883e", c2: "#ffc27a", name: "Cam" },
  { c1: "#8e4ec6", c2: "#cda8f0", name: "Tím" },
  { c1: "#d6409f", c2: "#ff93cf", name: "Hồng" },
  { c1: "#3e63dd", c2: "#9eb1ff", name: "Chàm" },
  { c1: "#30a46c", c2: "#8be0a9", name: "Xanh lá" },
  { c1: "#ab6400", c2: "#f3c969", name: "Nâu mật" },
  { c1: "#5c6a7e", c2: "#aab6c8", name: "Xám" },
];
export const MASCOT_EYES = ["round", "smile", "wink"] as const;

/** The inner drawing (a 64 x 64 tile) of a mascot, as SVG markup made only from the fixed
 *  shapes above and four small numbers: nothing from the user reaches it. */
export function mascotMarkup(spec: MascotSpec): string {
  const pal = MASCOT_PALETTES[spec.pal] ??
    MASCOT_PALETTES[0] ?? { c1: "#2f7cf6", c2: "#76b4ff" };
  const { c1, c2 } = pal;
  const C: Colors = {
    b: mix(c1, c2, 0.28),
    l: mix(c2, "#ffffff", 0.6),
    d: mix(c1, "#0a1020", 0.3),
    p: mix("#ff8fb0", c2, 0.25),
    g: mix(c2, "#ffffff", 0.35),
    s: mix(c1, "#0a1020", 0.78),
  };
  const tile = mix(c2, "#ffffff", 0.74);
  const set = MASCOT_SETS[spec.set] ?? MASCOT_SETS[0];
  const shape = set?.shapes[spec.shape] ?? set?.shapes[0];
  return `<circle cx="32" cy="32" r="32" fill="${tile}"/><g transform="translate(5.8 6.4) scale(.82)">${shape?.draw(C, spec.eye) ?? ""}</g>`;
}

const SPEC = /^mascot:([0-1]):([0-9]):([0-9]):([0-2])$/;

/** ``mascot:<set>:<shape>:<palette>:<eyes>`` (what an assistant's note keeps) as numbers. */
export function parseMascot(
  value: string | null | undefined,
): MascotSpec | null {
  const m = SPEC.exec(value ?? "");
  return m
    ? {
        set: Number(m[1]),
        shape: Number(m[2]),
        pal: Number(m[3]),
        eye: Number(m[4]),
      }
    : null;
}

export function mascotString(spec: MascotSpec): string {
  return `mascot:${spec.set}:${spec.shape}:${spec.pal}:${spec.eye}`;
}

/** A mascot for an assistant that has none yet, the same one every time for the same name. */
export function defaultMascot(seed: string): MascotSpec {
  let h = 2166136261;
  for (const ch of seed) h = Math.imul(h ^ ch.charCodeAt(0), 16777619) >>> 0;
  return {
    set: h % 2,
    shape: (h >>> 3) % 8,
    pal: (h >>> 7) % MASCOT_PALETTES.length,
    eye: (h >>> 12) % 2,
  };
}
