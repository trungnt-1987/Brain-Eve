// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react';
import { defineConfig, type Plugin } from 'vite';

/** Build id for "Eve có bản mới" (round 12 P3): a hash of the built file names, which carry
 * content hashes, so the same code always gives the same id. index.html gets it in
 * <meta name="eve-build">; /version.json repeats it for open pages to compare. */
function buildStamp(): Plugin {
  let id = '';
  return {
    name: 'eve-build-stamp',
    apply: 'build',
    transformIndexHtml: {
      order: 'post',
      handler(_html, ctx) {
        id = shortHash(Object.keys(ctx.bundle ?? {}).sort().join('\n'));
        return [{ tag: 'meta', attrs: { name: 'eve-build', content: id }, injectTo: 'head' }];
      },
    },
    generateBundle: {
      order: 'post',
      handler() {
        this.emitFile({ type: 'asset', fileName: 'version.json', source: `${JSON.stringify({ build: id })}\n` });
      },
    },
  };
}

/** The app's name and icons for "Cài Eve lên máy" (M12, 03/12). Behind a sign-in proxy such as
 * Cloudflare Access, browsers and the Android/Windows installers fetch icons without the
 * sign-in cookie and get the login page, so the app showed a letter instead of the logo. The
 * icons therefore travel inside the manifest (and the iOS home-screen icon inside index.html)
 * as data: URLs: nothing to fetch, nothing to let through the proxy. The manifest itself is
 * fetched with the cookie (crossorigin="use-credentials" in index.html). */
function inlineAppIcons(): Plugin {
  const MANIFEST = 'src/pwa/manifest.webmanifest';
  const TOUCH_ICON = '/app-icons/apple-touch-icon.png';
  let root = '';
  let manifest = '';
  let touchIcon = '';
  const dataUrl = (bytes: Uint8Array) => {
    let binary = '';
    for (let i = 0; i < bytes.length; i += 0x8000) {
      binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    }
    return `data:image/png;base64,${btoa(binary)}`;
  };
  return {
    name: 'eve-inline-app-icons',
    apply: 'build',
    configResolved(config) {
      root = config.root;
    },
    async buildStart() {
      const read = (path: string) => this.fs.readFile(`${root}/${path}`);
      const source = JSON.parse(new TextDecoder().decode(await read(MANIFEST))) as {
        icons: { src: string; type: string }[];
      };
      for (const icon of source.icons) {
        if (icon.type !== 'image/png' || !icon.src.startsWith('/app-icons/')) {
          throw new Error(`manifest icon must be a PNG under /app-icons/: ${icon.src}`);
        }
        icon.src = dataUrl(await read(`public${icon.src}`));
      }
      manifest = `${JSON.stringify(source, null, 2)}\n`;
      touchIcon = dataUrl(await read(`public${TOUCH_ICON}`));
    },
    transformIndexHtml(html) {
      if (!html.includes(`href="${TOUCH_ICON}"`)) throw new Error('index.html lost its apple-touch-icon');
      return html.replace(`href="${TOUCH_ICON}"`, `href="${touchIcon}"`);
    },
    generateBundle() {
      this.emitFile({ type: 'asset', fileName: 'manifest.webmanifest', source: manifest });
    },
  };
}

/** The words of each language are a file of their own (src/i18n/index.ts). index.html names them: the
 * Vietnamese ones, the language Eve starts in, are fetched along with the code; both belong to the frame
 * that public/sw.js keeps, so an installed Eve opens offline in the language chosen. */
function languageFiles(): Plugin {
  return {
    name: 'eve-language-files',
    apply: 'build',
    transformIndexHtml: {
      order: 'post',
      handler(_html, ctx) {
        const file = (lang: string) => {
          const found = Object.values(ctx.bundle ?? {}).find(
            (one) => one.type === 'chunk' && one.facadeModuleId?.endsWith(`/src/i18n/${lang}.json`),
          );
          if (!found) throw new Error(`no file with the words of "${lang}"`);
          return `/${found.fileName}`;
        };
        return [
          { tag: 'link', attrs: { rel: 'modulepreload', crossorigin: true, href: file('vi') }, injectTo: 'head' },
          { tag: 'link', attrs: { rel: 'eve-language', href: file('en') }, injectTo: 'head' },
        ];
      },
    },
  };
}

/** 16 hex digits: two FNV-1a hashes. Not for security, only to tell builds apart. */
function shortHash(text: string): string {
  let a = 0x811c9dc5;
  let b = 0x01000193 ^ text.length;
  for (let i = 0; i < text.length; i += 1) {
    const c = text.charCodeAt(i);
    a = Math.imul(a ^ c, 0x01000193) >>> 0;
    b = Math.imul(b ^ c, 0x5bd1e995) >>> 0;
  }
  return a.toString(16).padStart(8, '0') + b.toString(16).padStart(8, '0');
}

// The dev server proxies /api to the local Eve server so cookies stay same-origin.
export default defineConfig({
  plugins: [react(), buildStamp(), languageFiles(), inlineAppIcons()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: false },
      '/ws': { target: 'ws://127.0.0.1:8000', ws: true },
    },
  },
  build: {
    sourcemap: false,
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test-setup.ts'],
    css: false,
  },
});
