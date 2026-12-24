// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// @vitest-environment jsdom
import { describe, expect, it } from 'vitest';

import i18n from '../i18n';
import { LEFT_ALONE, speakWindows } from './words';

/** What only makes sense to whoever runs a server. */
const SERVER_TALK = /\bEVE_(?!USE)[A-Z]|docker|systemctl|systemd|sudo|\bcontainer\b|\.env\b|docs\/|eve-sandbox|rclone\.conf|\bVPS\b|claude (auth|setup)/i;
const SERVER = { vi: /máy chủ (Eve|này|của mình)|trình duyệt này/i, en: /(the|this) (Eve )?server\b|this browser/i };

type Tree = { [key: string]: string | Tree };
const texts = (tree: Tree, path = ''): [string, string][] =>
  Object.entries(tree).flatMap(([key, value]) => (typeof value === 'string' ? [[path + key, value] as [string, string]] : texts(value, `${path}${key}.`)));

describe('the texts of Eve for Windows', () => {
  it.each(['vi', 'en'] as const)('speak of this computer, not of a server (%s)', async (language) => {
    // Every screen brings its texts, also those that load late.
    await Promise.all(Object.values(import.meta.glob('../**/{i18n,i18n-tasks}.ts')).map((load) => load()));
    speakWindows();
    const all = texts(i18n.getResourceBundle(language, 'translation') as Tree).filter(([key]) => !LEFT_ALONE.test(key));
    expect(all.length).toBeGreaterThan(2000);
    expect(all.filter(([, text]) => SERVER_TALK.test(text) || SERVER[language].test(text))).toEqual([]);
  });

  it('reach a screen that loads later', () => {
    speakWindows();
    i18n.addResourceBundle('vi', 'translation', { later: { text: 'Tệp nằm trên máy chủ Eve.' } }, true, false);
    expect(i18n.t('later.text', { lng: 'vi' })).toBe('Tệp nằm trên máy này.');
  });
});
