// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
// HMAC signing between Eve and this sidecar, in both directions.
//
// Same scheme as Eve's incoming webhooks (M5, "eve" scheme):
//   X-Eve-Timestamp: <unix seconds>
//   X-Eve-Signature: v1=<hex HMAC-SHA256(secret, "<timestamp>." + body)>
// Requests outside the tolerance window are refused and a signature is accepted only once.

import { createHmac, timingSafeEqual } from 'node:crypto';

export const TOLERANCE_SECONDS = 300;

export function sign(secret, timestamp, body) {
  const mac = createHmac('sha256', secret);
  mac.update(`${timestamp}.`);
  mac.update(body);
  return `v1=${mac.digest('hex')}`;
}

export function signedHeaders(secret, body, now = Date.now()) {
  const timestamp = Math.floor(now / 1000);
  return {
    'X-Eve-Timestamp': String(timestamp),
    'X-Eve-Signature': sign(secret, timestamp, body),
  };
}

/** Remembers accepted signatures until they fall out of the tolerance window. */
export class ReplayGuard {
  constructor(ttlMs = 2 * TOLERANCE_SECONDS * 1000, size = 5000) {
    this.ttlMs = ttlMs;
    this.size = size;
    this.seen = new Map();
  }

  add(key, now = Date.now()) {
    for (const [k, at] of this.seen) {
      if (at > now - this.ttlMs && this.seen.size < this.size) break;
      this.seen.delete(k);
    }
    if (this.seen.has(key)) return false;
    this.seen.set(key, now);
    return true;
  }
}

/** True only for a fresh, correctly signed, never-seen request. */
export function verify(secret, headers, body, replay, now = Date.now()) {
  const stamp = String(headers['x-eve-timestamp'] ?? '');
  const presented = String(headers['x-eve-signature'] ?? '');
  if (!/^\d{1,12}$/.test(stamp)) return false;
  const expected = Buffer.from(sign(secret, Number(stamp), body));
  const given = Buffer.from(presented);
  const valid = expected.length === given.length && timingSafeEqual(expected, given);
  const fresh = Math.abs(now / 1000 - Number(stamp)) <= TOLERANCE_SECONDS;
  return valid && fresh && replay.add(presented, now);
}
