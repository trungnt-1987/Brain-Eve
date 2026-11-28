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
  plugins: [react(), buildStamp()],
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
