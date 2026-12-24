// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// What stands over the screen on a phone (v0.1.29), the last one on top: only that one answers Esc and
// the browser's Back. Back closes it, as in any app, and the screen under it stays: the step back is
// undone before the router hears of it, so that a sheet with unsaved text can ask first. Computers and
// tablets have no layers: there Back is left alone.
export interface Layer {
  id: string;
  /** The layers it was opened from, outermost first. */
  over: readonly string[];
  close: () => void;
  /** A question stands over everything, also over what appears after it. */
  last?: boolean;
  /** Where it shows what the screen under it has to say. */
  slot?: HTMLElement | null;
}

const layers: Layer[] = [];
const watchers = new Set<() => void>();
const tellWatchers = () => watchers.forEach((watcher) => watcher());

export function addLayer(layer: Layer): () => void {
  // Two that appear at once (the phone was turned back): the inner one says so first, it stays on top.
  const inner = layers.findIndex((other) => other.over.includes(layer.id));
  const question = layer.last ? -1 : layers.findIndex((other) => other.last);
  const at = [inner, question].filter((index) => index >= 0);
  layers.splice(at.length > 0 ? Math.min(...at) : layers.length, 0, layer);
  addTwin();
  tellWatchers();
  return () => {
    layers.splice(layers.indexOf(layer), 1);
    tellWatchers();
  };
}

export const isOnTop = (id: string): boolean => layers[layers.length - 1]?.id === id;

export const topSlot = (): HTMLElement | null => [...layers].reverse().find((layer) => layer.slot)?.slot ?? null;
export const hasSlot = (slot: HTMLElement): boolean => layers.some((layer) => layer.slot === slot);
export function watchLayers(watcher: () => void): () => void {
  watchers.add(watcher);
  return () => void watchers.delete(watcher);
}

/** The step of the history the screen stands on (the router numbers them). */
let here: number | null = null;
let undoing = false;

function stepOf(state: unknown): number | null {
  const step = (state as { idx?: unknown } | null)?.idx;
  return typeof step === 'number' ? step : null;
}

/** The first screen of a visit (a link, the app just opened) has no step of Eve under it: Back would leave Eve
 * with the sheet still open. While something opens over it, it gets a copy of itself as step 1. The copy is
 * marked in the history itself, so that it is known again after a reload. */
let twin = false;
const isTwin = (state: unknown): boolean => stepOf(state) === 1 && (state as { twin?: unknown }).twin === true;
/** The screen that is drawn, as the browser keeps it. */
let screen: { state: unknown; url: string } | null = null;

function addTwin(): void {
  const state: unknown = window.history.state;
  if (here !== 0 || stepOf(state) !== 0) return;
  window.history.pushState({ ...(state as object), idx: 1, twin: true }, '');
  here = 1;
  twin = true;
}

/** The shell says that a screen was drawn. */
export function noteStep(): void {
  const state: unknown = window.history.state;
  const step = stepOf(state);
  // The router put another address on the copy (a filter, a tab): it is the first screen still.
  if (twin && here === 1 && step === 1 && !isTwin(state)) window.history.replaceState({ ...(state as object), twin: true }, '');
  else twin = isTwin(state);
  here = step;
  screen = { state: window.history.state, url: window.location.href };
}

function returnHere(): void {
  window.setTimeout(() => {
    const now = stepOf(window.history.state);
    if (now === null || here === null || now === here) undoing = false;
    else window.history.go(here - now);
  });
}

function onPop(event: PopStateEvent): void {
  const to = stepOf(event.state);
  if (undoing) {
    event.stopImmediatePropagation();
    if (to === here) undoing = false;
    else returnHere();
    return;
  }
  const top = layers[layers.length - 1];
  if (to === null || here === null) return;
  if (to >= here || (!top && !(twin && here === 1 && to === 0))) {
    // The router draws nothing anew between the two copies of one screen, so ``noteStep`` is not called then.
    here = to;
    twin = isTwin(event.state);
    return;
  }
  if (!top) {
    // From the copy to the screen it was made of: nothing changes to the eye, so Back goes on from there.
    event.stopImmediatePropagation();
    twin = false;
    here = 0;
    if (screen) window.history.replaceState({ ...(screen.state as object), idx: 0, twin: undefined }, '', screen.url);
    window.history.back();
    return;
  }
  event.stopImmediatePropagation();
  undoing = true;
  returnHere();
  top.close();
}
// Before the router's own listener, whichever came first.
window.addEventListener('popstate', onPop, true);
