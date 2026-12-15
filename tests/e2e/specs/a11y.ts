// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// axe-core on every screen (M9 PR10b, round 12 P5): WCAG 2.0/2.1 level A and AA, light and
// dark, used by the desktop spec (11-a11y) and the phone spec (mobile-a11y).
import AxeBuilder from '@axe-core/playwright';
import { expect, type Page } from '@playwright/test';

/** Every screen of the app, by address, with the heading it shows. */
export const SCREENS: { path: string; heading: string }[] = [
  { path: '/overview', heading: 'Overview' },
  { path: '/chat', heading: 'Chat with Eve' },
  { path: '/projects', heading: 'Projects' },
  { path: '/tasks', heading: 'Tasks' },
  { path: '/brain', heading: 'Second Brain' },
  { path: '/learning', heading: 'Self-learning' },
  { path: '/connections', heading: 'MCP connections' },
  { path: '/connections/library', heading: 'MCP connections' },
  { path: '/channels', heading: 'Messaging channels' },
  { path: '/webhooks', heading: 'Webhooks' },
  { path: '/notifications', heading: 'Notifications' },
  { path: '/settings/display', heading: 'Settings' },
  { path: '/settings/notify', heading: 'Settings' },
  { path: '/settings/voice', heading: 'Settings' },
  { path: '/settings/account', heading: 'Settings' },
  { path: '/settings/shortcuts', heading: 'Settings' },
  { path: '/settings/about', heading: 'Settings' },
  { path: '/settings/brains', heading: 'Settings' },
  { path: '/settings/models', heading: 'Settings' },
  { path: '/settings/tools', heading: 'Settings' },
  { path: '/settings/backup', heading: 'Settings' },
  { path: '/settings/update', heading: 'Settings' },
];

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'];

/** Run axe on the page as it is now; returns one readable line per violation. */
export async function axeProblems(page: Page, where: string): Promise<string[]> {
  const result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
  return result.violations.map(
    (v) =>
      `${where}: ${v.id} (${v.impact ?? '?'}) x${v.nodes.length}: ${v.nodes
        .slice(0, 3)
        .map((n) => n.target.join(' '))
        .join(' | ')}`,
  );
}

/** Open every screen in light and dark and collect what axe finds. */
export async function checkEveryScreen(page: Page, label: string): Promise<void> {
  const problems: string[] = [];
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme, reducedMotion: 'reduce' });
    for (const screen of SCREENS) {
      await page.goto(screen.path);
      await expect(page.getByRole('heading', { level: 1, name: screen.heading, exact: true })).toBeVisible();
      // Let lists and charts that load after the heading arrive.
      await page.waitForLoadState('networkidle');
      problems.push(...(await axeProblems(page, `${label} ${scheme} ${screen.path}`)));
    }
  }
  expect(problems, problems.join('\n')).toEqual([]);
}

/** The smallest touch target on a phone (round 12, P5): 44 by 44 CSS pixels. */
export const TOUCH_MIN = 44;

/**
 * Every visible control on the page that is smaller than TOUCH_MIN on either side, one line each.
 * What a finger touches is measured: a check box or a hidden switch input counts by its label.
 * Links inside a sentence are left out, as WCAG 2.5.5 allows; so are disabled controls and
 * anything off screen, hidden, inert or under aria-hidden.
 */
export async function smallTargets(page: Page, where: string): Promise<string[]> {
  const found = await page.evaluate((min) => {
    const SELECTOR = [
      'button', 'a[href]', 'input', 'select', 'textarea', 'summary',
      '[role="button"]', '[role="tab"]', '[role="link"]', '[role="checkbox"]', '[role="switch"]',
      '[role="menuitem"]', '[role="option"]', '[role="radio"]',
    ].join(', ');
    const lines = new Set<string>();
    for (const el of Array.from(document.querySelectorAll<HTMLElement>(SELECTOR))) {
      if (el.closest('[inert], [aria-hidden="true"]')) continue;
      if ((el as HTMLButtonElement).disabled || el.getAttribute('aria-disabled') === 'true') continue;
      if (el instanceof HTMLInputElement && el.type === 'hidden') continue;
      let target: HTMLElement = el;
      if (el instanceof HTMLInputElement || el instanceof HTMLSelectElement || el instanceof HTMLTextAreaElement) {
        const label = el.closest('label') ?? (el.id ? document.querySelector<HTMLElement>(`label[for="${CSS.escape(el.id)}"]`) : null);
        const own = el.getBoundingClientRect();
        if (label && (['checkbox', 'radio'].includes((el as HTMLInputElement).type) || own.width < 2 || own.height < 2)) target = label;
      }
      if (!target.checkVisibility({ checkOpacity: false, checkVisibilityCSS: true })) continue;
      const box = target.getBoundingClientRect();
      if (box.width < 1 || box.height < 1) continue;
      if (box.right <= 0 || box.left >= window.innerWidth || box.bottom <= 0) continue; // off screen: a closed panel, the skip link until focused
      if (target.tagName === 'A' && getComputedStyle(target).display === 'inline') continue; // a link in a sentence
      // The top bar tools are 36 px squares with an invisible 4 px margin (::after, inset -4px), so a finger
      // meets 44 px (owner 15/12; web/src/shell/shell.css).
      const margin = target.classList.contains('tool-btn') ? 8 : 0;
      if (box.width + margin >= min - 0.5 && box.height + margin >= min - 0.5) continue;
      const name = (el.getAttribute('aria-label') ?? target.textContent ?? '').trim().replace(/\s+/g, ' ').slice(0, 40);
      const cls = (target.getAttribute('class') ?? '').split(/\s+/).filter(Boolean).slice(0, 2).join('.');
      lines.add(`${target.tagName.toLowerCase()}${cls ? '.' + cls : ''} "${name}" ${Math.round(box.width)}x${Math.round(box.height)}`);
    }
    return Array.from(lines);
  }, TOUCH_MIN);
  return found.map((line) => `${where}: ${line}`);
}
