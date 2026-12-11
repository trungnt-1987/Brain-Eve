// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Sends signed events to Eve's channel webhook over the private Docker network.
// node:http is used (not fetch) because Eve checks the Host header against its allow-list and
// fetch does not let us set Host.

import { request as httpRequest } from 'node:http';
import { randomBytes } from 'node:crypto';
import { request as httpsRequest } from 'node:https';

import { log } from './log.js';
import { signedHeaders } from './signing.js';

export class EveClient {
  constructor({ baseUrl, webhookPath, secret, hostHeader = 'localhost', timeoutMs = 10000 }) {
    this.baseUrl = baseUrl;
    this.setPath(webhookPath);
    this.secret = secret;
    this.hostHeader = hostHeader;
    this.timeoutMs = timeoutMs;
  }

  /** Point events at another webhook path (Eve rewrote link.json: new path or another Brain). */
  setPath(webhookPath) {
    const url = new URL(webhookPath, this.baseUrl);
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password) {
      throw new Error('EVE_URL must be http(s) without credentials');
    }
    // Without a Brain id for the Brain made from v0.0.x data, else /webhooks/b/<id>/ch/... (ADR 0012).
    if (!/^\/webhooks\/(b\/[a-z0-9]{8}\/)?ch\/zalo_personal\//.test(url.pathname)) {
      throw new Error('EVE_WEBHOOK_PATH must be the path printed by: eve channel url zalo_personal');
    }
    this.url = url;
  }

  /** POST one event. Resolves with the HTTP status; rejects on network errors. */
  event(payload) {
    // The nonce makes every body unique, so two equal events in one second are not replays.
    const body = Buffer.from(JSON.stringify({ ...payload, nonce: randomBytes(8).toString('hex') }));
    const send = this.url.protocol === 'https:' ? httpsRequest : httpRequest;
    return new Promise((resolve, reject) => {
      const req = send(
        this.url,
        {
          method: 'POST',
          timeout: this.timeoutMs,
          headers: {
            Host: this.hostHeader,
            'Content-Type': 'application/json',
            'Content-Length': body.length,
            ...signedHeaders(this.secret, body),
          },
        },
        (res) => {
          res.resume();
          res.on('end', () => {
            const status = res.statusCode ?? 0;
            // 401: wrong secret or path, or the channel is off in Eve; 429: rate limited.
            if (status < 200 || status >= 300) log('warning', 'eve refused event', { status, type: payload?.type });
            resolve(status);
          });
        },
      );
      req.on('timeout', () => req.destroy(new Error('timeout')));
      req.on('error', reject);
      req.end(body);
    });
  }
}
