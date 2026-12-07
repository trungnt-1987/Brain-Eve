// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Third-party works shown in Cài đặt > Giới thiệu (round 12 S7). The web list names every
// runtime dependency of web/package.json (thirdParty.test.ts keeps it in step with the
// package files); the server's own list comes from the server, with versions.

export interface Work {
  name: string;
  license: string;
  /** Who holds the copyright, when THIRD_PARTY_NOTICES.md names them. */
  by?: string;
  /** Full license text served with the web app (web/public/licenses/). */
  text?: string;
}

/** Works THIRD_PARTY_NOTICES.md lists as included in Eve One, and the Codex program the server
 * image carries (its notes; license and NOTICE at /usr/local/share/doc/codex/ in the image). */
export const INCLUDED: readonly Work[] = [
  { name: 'harness2', license: 'Apache-2.0', by: 'Google LLC' },
  { name: 'OpenAI Codex CLI 0.174.0', license: 'Apache-2.0', by: 'OpenAI' },
  { name: 'Piper (piper-tts) 1.9.0', license: 'GPL-3.0-or-later', by: 'Open Home Foundation' },
  { name: 'Piper voice vi_VN vais1000 (VAIS-1000 data)', license: 'MIT, CC-BY-4.0', by: 'rhasspy/piper-voices' },
  {
    name: 'Be Vietnam Pro',
    license: 'OFL-1.1',
    by: 'The Be Vietnam Pro Project Authors',
    text: '/licenses/be-vietnam-pro-OFL-1.1.txt',
  },
  {
    name: 'highlight.js',
    license: 'BSD-3-Clause',
    by: 'Ivan Sagalaev and contributors',
    text: '/licenses/highlight.js-BSD-3-Clause.txt',
  },
  {
    name: 'Simple Icons (5 logos)',
    license: 'CC0-1.0',
    by: 'Simple Icons Collaborators',
    text: '/licenses/simple-icons-CC0-1.0.txt',
  },
];

/** Runtime dependencies of the web app (dependencies in web/package.json), and the d3 parts
 * d3-force pulls in. */
export const WEB_PACKAGES: readonly Work[] = [
  { name: '@fontsource/be-vietnam-pro', license: 'OFL-1.1' },
  { name: 'd3-force', license: 'ISC' },
  { name: 'd3-dispatch', license: 'ISC' },
  { name: 'd3-quadtree', license: 'ISC' },
  { name: 'd3-timer', license: 'ISC' },
  { name: 'highlight.js', license: 'BSD-3-Clause' },
  { name: 'i18next', license: 'MIT' },
  { name: 'lucide-react', license: 'ISC' },
  { name: 'react', license: 'MIT' },
  { name: 'react-dom', license: 'MIT' },
  { name: 'react-i18next', license: 'MIT' },
  { name: 'react-markdown', license: 'MIT' },
  { name: 'react-router', license: 'MIT' },
  { name: 'rehype-highlight', license: 'MIT' },
  { name: 'remark-gfm', license: 'MIT' },
];
