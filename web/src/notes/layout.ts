// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Where each note sits in the graph. Positions are in "world" units around (0, 0); the canvas
// scales them to fit. Nodes that already have a position (remembered, or dragged) keep it and
// only the new ones are placed. The forces come from d3-force (ISC, round 9 G1), which uses a
// Barnes-Hut tree and its own seeded random source, so the same notes give the same picture.
// Only new notes cost time: placed ones keep their place and an unchanged graph is not laid out
// again.
import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY, type SimulationNodeDatum } from 'd3-force';

export interface Pos {
  x: number;
  y: number;
}

export interface LayoutInput {
  ids: readonly string[];
  /** Index pairs into ids. */
  links: readonly (readonly [number, number])[];
}

interface Node extends SimulationNodeDatum {
  index: number;
}

/** Fewer rounds for large graphs: the picture settles anyway and the page stays responsive. */
function roundsFor(n: number): number {
  if (n > 2000) return 80;
  if (n > 800) return 150;
  return 300;
}

/**
 * The layout runs on the page's main thread, so it stops after this long even if rounds are
 * left (a very large vault gets a rougher picture instead of a frozen tab). Placing a few new
 * notes among placed ones needs much less time than a first layout.
 */
const FIRST_BUDGET_MS = 1500;
const ADD_BUDGET_MS = 250;
const ADD_ROUNDS = 60;

/**
 * Place the notes: every note pushes the others away, links pull, a weak pull to the centre
 * keeps islands close. Nodes found in ``fixed`` keep their place; a new note starts beside a
 * linked note that already has one, so adding a note does not reshuffle the picture.
 */
export function computeLayout(input: LayoutInput, fixed: ReadonlyMap<string, Pos> = new Map()): Map<string, Pos> {
  const n = input.ids.length;
  const placed = input.ids.filter((id) => fixed.has(id)).length;
  // Nothing new (an autosave reloads the same notes): no simulation at all.
  if (placed === n) return new Map(input.ids.map((id) => [id, fixed.get(id) as Pos]));
  const nodes: Node[] = input.ids.map((id, index) => {
    const known = fixed.get(id);
    return known ? { index, x: known.x, y: known.y, fx: known.x, fy: known.y } : { index };
  });
  // New notes linked to a placed note start next to it (small fixed offset, no randomness).
  const neighbour = new Map<number, number>();
  for (const [a, b] of input.links) {
    if (nodes[a]?.fx === undefined && nodes[b]?.fx !== undefined && !neighbour.has(a)) neighbour.set(a, b);
    if (nodes[b]?.fx === undefined && nodes[a]?.fx !== undefined && !neighbour.has(b)) neighbour.set(b, a);
  }
  for (const [i, j] of neighbour) {
    const node = nodes[i];
    const near = nodes[j];
    if (!node || !near) continue;
    const angle = (i * 2.399963) % (Math.PI * 2);
    node.x = (near.x ?? 0) + Math.cos(angle) * 30;
    node.y = (near.y ?? 0) + Math.sin(angle) * 30;
  }
  const links = input.links
    .filter(([a, b]) => a !== b && a >= 0 && b >= 0 && a < n && b < n)
    .map(([a, b]) => ({ source: a, target: b }));
  const simulation = forceSimulation<Node>(nodes)
    .force('charge', forceManyBody<Node>().strength(-110).distanceMax(700))
    .force('link', forceLink<Node, { source: number; target: number }>(links).distance(70).strength(0.4))
    .force('collide', forceCollide<Node>(14))
    .force('x', forceX<Node>(0).strength(0.04))
    .force('y', forceY<Node>(0).strength(0.04))
    .stop();
  const first = placed === 0;
  const rounds = first ? roundsFor(n) : Math.min(roundsFor(n), ADD_ROUNDS);
  const deadline = performance.now() + (first ? FIRST_BUDGET_MS : ADD_BUDGET_MS);
  for (let i = 0; i < rounds; i += 1) {
    simulation.tick();
    if (performance.now() > deadline) break;
  }
  const out = new Map<string, Pos>();
  nodes.forEach((node, i) => {
    const id = input.ids[i];
    if (id !== undefined) out.set(id, { x: node.x ?? 0, y: node.y ?? 0 });
  });
  return out;
}

// ---- remembered positions (round 9, G4: in this browser) ---------------------------------
const POS_KEY = 'eve.brain.pos.';
/** Above this many notes the positions are not stored (a few hundred KB of storage). */
const POS_MAX = 3000;

export function loadPositions(brain: string): Map<string, Pos> {
  try {
    const raw = JSON.parse(localStorage.getItem(POS_KEY + brain) ?? 'null') as unknown;
    if (raw && typeof raw === 'object') {
      const out = new Map<string, Pos>();
      for (const [id, value] of Object.entries(raw as Record<string, unknown>)) {
        if (Array.isArray(value) && value.length === 2 && value.every((v) => Number.isFinite(v))) {
          out.set(id, { x: Number(value[0]), y: Number(value[1]) });
        }
      }
      return out;
    }
  } catch {
    // nothing stored, or storage blocked
  }
  return new Map();
}

export function savePositions(brain: string, positions: ReadonlyMap<string, Pos>): void {
  if (positions.size > POS_MAX) return;
  const flat: Record<string, [number, number]> = {};
  for (const [id, p] of positions) flat[id] = [Math.round(p.x), Math.round(p.y)];
  try {
    localStorage.setItem(POS_KEY + brain, JSON.stringify(flat));
  } catch {
    // quota or private window: positions are recomputed next time
  }
}
