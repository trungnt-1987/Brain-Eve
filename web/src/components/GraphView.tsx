// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { useMemo } from 'react';

import type { GraphData } from '../brainApi';

interface Props {
  data: GraphData;
  onSelect: (path: string) => void;
}

const WIDTH = 720;
const at = (values: Float64Array, i: number): number => values[i] ?? 0;
const HEIGHT = 480;

// Small deterministic force layout (no dependency): nodes start on a circle, edges pull,
// every pair pushes, and positions are clamped to the canvas.
export function layout(data: GraphData, iterations = 200): Map<string, { x: number; y: number }> {
  const n = data.nodes.length;
  const index = new Map(data.nodes.map((node, i) => [node.id, i]));
  const xs = new Float64Array(n);
  const ys = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    const angle = (2 * Math.PI * i) / Math.max(1, n);
    xs[i] = WIDTH / 2 + 180 * Math.cos(angle);
    ys[i] = HEIGHT / 2 + 160 * Math.sin(angle);
  }
  const links: [number, number][] = [];
  for (const edge of data.edges) {
    const a = index.get(edge.source);
    const b = index.get(edge.target);
    if (a !== undefined && b !== undefined) links.push([a, b]);
  }
  const ideal = Math.sqrt((WIDTH * HEIGHT) / Math.max(1, n)) * 0.6;
  const fx = new Float64Array(n);
  const fy = new Float64Array(n);
  for (let step = 0; step < iterations; step++) {
    fx.fill(0);
    fy.fill(0);
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        const dx = at(xs, i) - at(xs, j) || 0.01;
        const dy = at(ys, i) - at(ys, j) || 0.01;
        const dist = Math.max(1, Math.hypot(dx, dy));
        const push = (ideal * ideal) / dist / dist;
        fx[i] = at(fx, i) + dx * push;
        fy[i] = at(fy, i) + dy * push;
        fx[j] = at(fx, j) - dx * push;
        fy[j] = at(fy, j) - dy * push;
      }
    }
    for (const [a, b] of links) {
      const dx = at(xs, a) - at(xs, b);
      const dy = at(ys, a) - at(ys, b);
      const pull = Math.max(1, Math.hypot(dx, dy)) / ideal;
      fx[a] = at(fx, a) - dx * pull;
      fy[a] = at(fy, a) - dy * pull;
      fx[b] = at(fx, b) + dx * pull;
      fy[b] = at(fy, b) + dy * pull;
    }
    const temperature = 30 * (1 - step / iterations) + 1;
    for (let i = 0; i < n; i++) {
      const len = Math.max(1, Math.hypot(at(fx, i), at(fy, i)));
      const move = Math.min(len, temperature) / len;
      xs[i] = Math.min(WIDTH - 20, Math.max(20, at(xs, i) + at(fx, i) * move));
      ys[i] = Math.min(HEIGHT - 20, Math.max(20, at(ys, i) + at(fy, i) * move));
    }
  }
  return new Map(data.nodes.map((node, i) => [node.id, { x: xs[i] ?? 0, y: ys[i] ?? 0 }]));
}

export function GraphView({ data, onSelect }: Props) {
  const pos = useMemo(() => layout(data), [data]);
  return (
    <svg className="graph" viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label="graph">
      {data.edges.map((edge) => {
        const a = pos.get(edge.source);
        const b = pos.get(edge.target);
        if (!a || !b) return null;
        return (
          <line key={`${edge.source}>${edge.target}`} x1={a.x} y1={a.y} x2={b.x} y2={b.y} className="edge" />
        );
      })}
      {data.nodes.map((node) => {
        const p = pos.get(node.id) ?? { x: 0, y: 0 };
        return (
          <g
            key={node.id}
            className={`node folder-${node.folder || 'root'}${node.missing ? ' missing' : ''}`}
            transform={`translate(${p.x},${p.y})`}
            onClick={() => !node.missing && onSelect(node.id)}
          >
            <circle r={node.missing ? 4 : 7} />
            <text x={10} y={4}>
              {node.title}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
