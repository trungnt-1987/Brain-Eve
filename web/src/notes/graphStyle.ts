// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Colours and labels shared by the two graph views (3D sphere and flat 2D). Everything comes
// from CSS variables, so dark mode and the six palettes apply without extra code: folder colours
// --cat-N (round 9, G2) and the sphere colours --fx-c0..3 (dust, rings, logo, pulse).
import { CATEGORY_COLORS } from './groups';

export type Rgb = [number, number, number];

export interface GraphColors {
  dark: boolean;
  cats: string[];
  /** Dust, rings, logo, pulse. */
  fx: [string, string, string, string];
  bg: string;
  ink: string;
  muted: string;
  font: string;
}

function read(style: CSSStyleDeclaration, name: string, fallback: string): string {
  return style.getPropertyValue(name).trim() || fallback;
}

/** "#abc", "#aabbcc" or "rgb(1 2 3)" / "rgb(1, 2, 3)" to 0..1 channels; anything else is grey. */
export function toRgb(value: string): Rgb {
  const v = value.trim();
  const hex = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(v);
  if (hex) {
    let h = hex[1] ?? '';
    if (h.length === 3) h = h.replace(/./g, (c) => c + c);
    return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255) as Rgb;
  }
  const rgb = /^rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)/i.exec(v);
  if (rgb) return [Number(rgb[1]) / 255, Number(rgb[2]) / 255, Number(rgb[3]) / 255];
  return [0.5, 0.55, 0.62];
}

/** Dark mode is read from the page background, so it also covers "follow the system" and the schedule. */
export function isDarkColor(value: string): boolean {
  const [r, g, b] = toRgb(value);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.4;
}

export function graphColors(el: Element): GraphColors {
  const style = getComputedStyle(el);
  const cats: string[] = [];
  for (let c = 0; c < CATEGORY_COLORS; c++) cats.push(read(style, `--cat-${c}`, '#52647b'));
  const bg = read(style, '--bg', '#f8fbff');
  return {
    dark: isDarkColor(bg),
    cats,
    fx: [
      read(style, '--fx-c0', '#1d5fa8'),
      read(style, '--fx-c1', '#0e6fd8'),
      read(style, '--fx-c2', '#0b3a75'),
      read(style, '--fx-c3', '#0a93f0'),
    ],
    bg,
    ink: read(style, '--ink', '#172941'),
    muted: read(style, '--muted', '#52647b'),
    font: read(style, '--f-body', 'system-ui'),
  };
}

export interface Label {
  text: string;
  x: number;
  /** The top of the dot; the label goes under it. */
  y: number;
  strong: boolean;
  /** 0..1, fades labels at the back of the sphere. */
  alpha?: number;
}

/** Label widths by font and text: measuring is the slow part of drawing labels every frame. */
const widths = new Map<string, number>();

/**
 * Draw the labels in the order given (most important first), skipping any that would cover one
 * already drawn, so a busy graph stays readable. Looks at no more than four times ``max``
 * labels. Returns how many were drawn.
 */
export function drawLabels(ctx: CanvasRenderingContext2D, labels: readonly Label[], colors: GraphColors, max = 80): number {
  const taken: [number, number, number, number][] = [];
  ctx.textAlign = 'center';
  ctx.textBaseline = 'alphabetic';
  ctx.lineJoin = 'round';
  ctx.lineWidth = 4;
  ctx.strokeStyle = colors.bg;
  ctx.fillStyle = colors.ink;
  let drawn = 0;
  let font = '';
  const limit = Math.min(labels.length, max * 4);
  for (let n = 0; n < limit && drawn < max; n++) {
    const label = labels[n] as Label;
    const text = label.text.length > 48 ? `${label.text.slice(0, 47)}…` : label.text;
    const want = `${label.strong ? 600 : 500} 12px ${colors.font}`;
    if (want !== font) {
      ctx.font = want;
      font = want;
    }
    const key = `${want}|${text}`;
    let w = widths.get(key);
    if (w === undefined) {
      if (widths.size > 4000) widths.clear();
      w = ctx.measureText(text).width + 8;
      widths.set(key, w);
    }
    const box: [number, number, number, number] = [label.x - w / 2, label.y - 12, label.x + w / 2, label.y + 4];
    if (!label.strong && taken.some((b) => box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1])) continue;
    taken.push(box);
    ctx.globalAlpha = label.alpha ?? 1;
    ctx.strokeText(text, label.x, label.y);
    ctx.fillText(text, label.x, label.y);
    drawn += 1;
  }
  ctx.globalAlpha = 1;
  return drawn;
}

/** True when the owner asked the system for less motion. */
export function prefersReducedMotion(): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}
