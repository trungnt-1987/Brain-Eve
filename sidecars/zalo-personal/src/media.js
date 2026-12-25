// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Download the photo, voice, video or file of a Zalo message for Eve (v0.0.3 3D, like
// ma_nguon-mau's zalo_view_media). The address comes from a message other people sent, so it is
// fetched carefully (risk: server-side request forgery):
// - https only, and only Zalo's own content hosts (below), on every redirect too (at most 3);
// - the host must not resolve to a private, loopback or link-local address;
// - at most ``maxBytes`` (default 25 MB) and 30 seconds; nothing is written to disk here.

import { lookup as dnsLookup } from 'node:dns';
import { request } from 'node:https';
import { isIP } from 'node:net';

import { SidecarError } from './bridge.js';

// Zalo's content delivery hosts only (security review 3D, finding 5: narrower than all of Zalo).
const HOSTS = ['zdn.vn', 'zadn.vn'];
const MAX_REDIRECTS = 3;
const TIMEOUT_MS = 30_000; // idle socket
const DEADLINE_MS = 60_000; // whole download (a slow drip cannot hold memory longer)
// Right after a photo or a video was sent, Zalo answers 202 (still being prepared): ask again.
const NOT_READY_WAITS_MS = [800, 1500, 2500, 4000];

export function allowedHost(hostname) {
  const host = String(hostname ?? '').toLowerCase().replace(/\.$/, '');
  if (!host || isIP(host)) return false;
  return HOSTS.some((base) => host === base || host.endsWith(`.${base}`));
}

/** True for addresses a download must never reach. */
export function privateAddress(address) {
  const ip = String(address ?? '').toLowerCase();
  if (isIP(ip) === 4) {
    const [a, b] = ip.split('.').map(Number);
    return (
      a === 0 || a === 10 || a === 127 || a >= 224 ||
      (a === 100 && b >= 64 && b <= 127) ||
      (a === 169 && b === 254) ||
      (a === 172 && b >= 16 && b <= 31) ||
      (a === 192 && b === 168) ||
      (a === 198 && (b === 18 || b === 19))
    );
  }
  if (isIP(ip) === 6) {
    if (ip === '::' || ip === '::1') return true;
    if (ip.startsWith('::ffff:')) return privateAddress(ip.slice(7));
    return /^(fc|fd|fe8|fe9|fea|feb|ff)/.test(ip);
  }
  return true;
}

/** dns.lookup that refuses a host when any of its addresses is private, so the connection goes
 * only where it was checked. Node 20+ asks for every address (``all``, autoSelectFamily): the
 * answer must then be a list (security review 3D, finding 2). */
export function safeLookup(hostname, options, callback, resolve = dnsLookup) {
  const opts = typeof options === 'object' && options ? options : {};
  resolve(hostname, { ...opts, all: true }, (error, addresses) => {
    if (error) return callback(error);
    const list = Array.isArray(addresses) ? addresses : [];
    if (!list.length || list.some((a) => privateAddress(a?.address))) {
      return callback(Object.assign(new Error('private address'), { code: 'EPRIVATE' }));
    }
    if (opts.all) return callback(null, list);
    return callback(null, list[0].address, list[0].family);
  });
}

function checkUrl(raw) {
  let url;
  try {
    url = new URL(String(raw ?? ''));
  } catch {
    throw new SidecarError('bad_media', 'not a media address');
  }
  if (url.protocol !== 'https:' || url.username || url.password || (url.port && url.port !== '443') || !allowedHost(url.hostname)) {
    throw new SidecarError('bad_media', 'only Zalo media addresses can be downloaded');
  }
  return url;
}

/** Fetch ``rawUrl``: { data: Buffer, content_type, size }. */
export async function fetchMedia(rawUrl, { maxBytes = 25 * 1024 * 1024, get = request, lookup = safeLookup, deadlineMs = DEADLINE_MS, waits = NOT_READY_WAITS_MS } = {}) {
  let url = checkUrl(rawUrl);
  const ends = Date.now() + deadlineMs;
  let asked = 0;
  for (let hop = 0; hop <= MAX_REDIRECTS; hop += 1) {
    const result = await new Promise((resolve, reject) => {
      const left = Math.max(1, ends - Date.now());
      const timer = setTimeout(() => {
        req.destroy(new SidecarError('media_unavailable', 'media took too long'));
        reject(new SidecarError('media_unavailable', 'media took too long'));
      }, left);
      timer.unref?.();
      const done = (fn) => (value) => {
        clearTimeout(timer);
        fn(value);
      };
      resolve = done(resolve);
      reject = done(reject);
      const req = get(url, { method: 'GET', timeout: TIMEOUT_MS, lookup, headers: { 'User-Agent': 'Mozilla/5.0' } }, (res) => {
        const status = res.statusCode ?? 0;
        if (status >= 300 && status < 400 && res.headers.location) {
          res.resume();
          resolve({ redirect: res.headers.location });
          return;
        }
        if (status === 202 && asked < waits.length) {
          res.resume();
          resolve({ wait: waits[asked] });
          return;
        }
        if (status !== 200) {
          res.resume();
          reject(new SidecarError('media_unavailable', `media answered ${status}`));
          return;
        }
        const declared = Number(res.headers['content-length']);
        if (Number.isFinite(declared) && declared > maxBytes) {
          res.destroy();
          reject(new SidecarError('too_large', 'media too large'));
          return;
        }
        const chunks = [];
        let size = 0;
        res.on('data', (chunk) => {
          size += chunk.length;
          if (size > maxBytes) {
            res.destroy();
            reject(new SidecarError('too_large', 'media too large'));
            return;
          }
          chunks.push(chunk);
        });
        res.on('end', () =>
          resolve({ data: Buffer.concat(chunks), content_type: String(res.headers['content-type'] ?? '').slice(0, 100), size }),
        );
        res.on('error', reject);
      });
      req.on('timeout', () => req.destroy(new SidecarError('media_unavailable', 'media timed out')));
      req.on('error', (error) => reject(error instanceof SidecarError ? error : new SidecarError('media_unavailable', 'media not reachable')));
      req.end();
    });
    if (result.wait !== undefined) {
      asked += 1;
      hop -= 1; // the same address again, not a redirect
      if (Date.now() + result.wait >= ends) throw new SidecarError('media_unavailable', 'media not ready yet');
      await new Promise((resolve) => setTimeout(resolve, result.wait));
      continue;
    }
    if (!result.redirect) return result;
    url = checkUrl(new URL(result.redirect, url).toString());
  }
  throw new SidecarError('media_unavailable', 'too many redirects');
}
