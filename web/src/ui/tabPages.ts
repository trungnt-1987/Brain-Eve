// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// A tab bar wider than the phone is cut into pages (owner 24/12/2026): a swipe turns a whole page, no
// tab is cut in half and none shows on two pages. Every page but the last keeps a place of its own at
// the right for the arrows that say "more this way" (phoneKit PhoneTabs).
import { type RefObject, useCallback, useEffect, useLayoutEffect, useState } from 'react';

/** The place of the arrows. */
export const HINT_PX = 44;
/** The room at both ends of the bar, as on a bar that is not cut. */
const EDGE_PX = 4;

/** The index of the first tab of each page; one page when every tab fits. The pages hold about as many
 * tabs each: 7 tabs on two pages are 4 and 3, also where 5 would fit on the first. */
export function cutPages(widths: readonly number[], room: number): number[] {
  const sum = (from: number, to: number) => widths.slice(from, to).reduce((a, b) => a + b, 2 * EDGE_PX);
  if (sum(0, widths.length) <= room) return [0];
  const cut = (most: number) => {
    const starts = [0];
    for (let from = 0; ; starts.push(from)) {
      const rest = widths.length - from;
      if (rest === 1 || (rest <= most && sum(from, widths.length) <= room)) return starts;
      let to = from + 1;
      while (to - from < most && sum(from, to + 1) <= room - HINT_PX) to += 1;
      from = to;
    }
  };
  const fewest = cut(widths.length).length;
  const even = cut(Math.ceil(widths.length / fewest));
  return even.length === fewest ? even : cut(widths.length);
}

export interface TabPages {
  /** Null while every tab fits (or before the bar is measured). */
  starts: readonly number[] | null;
  /** The room after the last tab of a page, up to the edge of the bar, by its index. */
  gaps: Readonly<Record<number, number>>;
  /** No page after the one in view. */
  atEnd: boolean;
  next: () => void;
}

const NONE: Pick<TabPages, 'starts' | 'gaps'> = { starts: null, gaps: {} };
const calm = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;

/** Cuts the tabs in ``bar`` into pages, keeps the page of the open tab in view and follows the finger.
 * ``names``: what the tabs say, to measure again when it changes. */
export function useTabPages(bar: RefObject<HTMLElement | null>, selected: number, names: string): TabPages {
  const [layout, setLayout] = useState(NONE);
  const [page, setPage] = useState(0);

  const measure = useCallback(() => {
    const box = bar.current;
    const room = box?.getBoundingClientRect().width ?? 0;
    if (!box || room === 0) return;
    const widths = [...box.querySelectorAll('[role="tab"]')].map((tab) => tab.getBoundingClientRect().width);
    const starts = cutPages(widths, room);
    if (starts.length < 2) {
      setLayout(NONE);
      return;
    }
    const gaps: Record<number, number> = {};
    starts.forEach((from, i) => {
      const to = starts[i + 1] ?? widths.length;
      gaps[to - 1] = Math.max(0, room - EDGE_PX - widths.slice(from, to).reduce((a, b) => a + b, 0));
    });
    setLayout((old) => (JSON.stringify(old) === JSON.stringify({ starts, gaps }) ? old : { starts, gaps }));
  }, [bar]);

  useLayoutEffect(measure, [measure, names, selected]);
  useEffect(() => {
    const box = bar.current;
    if (!box || typeof ResizeObserver === 'undefined') return undefined;
    // The bar itself (the phone was turned) and its tabs (the font has loaded, larger text).
    const watch = new ResizeObserver(measure);
    watch.observe(box);
    box.querySelectorAll('[role="tab"]').forEach((tab) => watch.observe(tab));
    return () => watch.disconnect();
  }, [bar, measure, names]);

  const { starts } = layout;
  const cuts = starts?.join() ?? '';
  const home = starts ? starts.filter((from) => from <= selected).length - 1 : 0;
  // The open tab may be on another page: a link, a remembered choice, the bar cut anew. A page the
  // person turned to stays while only a count on a tab changes.
  useLayoutEffect(() => {
    const box = bar.current;
    if (box && cuts) box.scrollLeft = home * box.getBoundingClientRect().width;
  }, [bar, cuts, home]);

  useEffect(() => {
    const box = bar.current;
    if (!box || !cuts) return undefined;
    const follow = () => setPage(Math.round(box.scrollLeft / (box.getBoundingClientRect().width || 1)));
    follow();
    box.addEventListener('scroll', follow, { passive: true });
    return () => box.removeEventListener('scroll', follow);
  }, [bar, cuts]);

  const next = () => {
    const box = bar.current;
    box?.scrollTo({ left: (page + 1) * box.getBoundingClientRect().width, behavior: calm() ? 'auto' : 'smooth' });
  };
  return { ...layout, atEnd: !starts || page >= starts.length - 1, next };
}
