// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Coverage of one account's messages (v0.0.3 3D, like ma_nguon-mau's javis-zalo sync log).
// Eve's Zalo tools read only what the sidecar captured itself: live, plus Zalo's replay of recent
// messages right after each connect. So "no message" can mean the contact did not write, or the
// message came while the connection was down (a restart, an update, another Zalo Web session)
// and the replay did not bring it back. A reader deciding "did the customer answer?" must be able
// to tell these apart, so every read carries a ``sync`` block from here.
//
// Kept: when coverage began, and the periods without a connection (including the time the
// sidecar itself was down, measured from the last heartbeat). A gap is "recovered" when the
// replay after it reached back past its start, or Zalo had nothing older. The file holds times
// only, never message content.

import { randomBytes } from 'node:crypto';
import { mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import { dirname } from 'node:path';

import { log } from './log.js';

/** Shorter drops are not a gap (the replay after a reconnect covers them). */
export const MIN_GAP_MS = 5000;
/** Heartbeat while connected; a sidecar-down gap starts at the last one. */
export const HEARTBEAT_MS = 60_000;
const MAX_GAPS = 100;
const MAX_REPORTED = 5;

export class SyncLog {
  constructor(path, { now = () => Date.now() } = {}) {
    this.path = path;
    this.now = now;
    this.state = { tracking_since: null, heartbeat: null, gaps: [] };
    this.downAt = null;
    this.current = null; // the gap the latest connect closed, waiting for its replay
    this.loaded = false;
    this.chain = Promise.resolve();
  }

  async load() {
    if (this.loaded) return;
    this.loaded = true;
    try {
      const data = JSON.parse(await readFile(this.path, 'utf8'));
      const num = (v) => (Number.isFinite(Number(v)) && Number(v) > 0 ? Number(v) : null);
      this.state.tracking_since = num(data?.tracking_since);
      this.state.heartbeat = num(data?.heartbeat);
      this.state.gaps = (Array.isArray(data?.gaps) ? data.gaps : [])
        .filter((g) => num(g?.from) && num(g?.to) && g.to >= g.from)
        .slice(-MAX_GAPS)
        .map((g) => ({ from: Number(g.from), to: Number(g.to), recovered: g.recovered === true }));
    } catch {
      // no file yet, or unreadable: start fresh (the next connect starts coverage)
    }
  }

  save() {
    const write = async () => {
      await mkdir(dirname(this.path), { recursive: true, mode: 0o700 });
      const tmp = `${this.path}.${randomBytes(4).toString('hex')}.tmp`;
      await writeFile(tmp, JSON.stringify(this.state), { mode: 0o600 });
      await rename(tmp, this.path);
    };
    const result = this.chain.then(write, write);
    this.chain = result.catch((error) => log('warning', 'sync log write failed', { error: error?.code }));
    return this.chain;
  }

  /** Another Zalo account logged in here: its coverage starts again. */
  async reset() {
    await this.load();
    this.state = { tracking_since: this.now(), heartbeat: this.now(), gaps: [] };
    this.current = null;
    this.downAt = null;
    await this.save();
  }

  /** The Zalo connection is up: close the gap since the last drop or the last heartbeat. */
  async connected() {
    await this.load();
    const now = this.now();
    const from = this.downAt ?? this.state.heartbeat;
    this.downAt = null;
    this.current = null;
    if (this.state.tracking_since === null) this.state.tracking_since = now;
    else if (from !== null && now - from >= MIN_GAP_MS) {
      this.current = { from, to: now, recovered: false };
      this.state.gaps.push(this.current);
      this.state.gaps = this.state.gaps.slice(-MAX_GAPS);
    }
    this.state.heartbeat = now;
    await this.save();
    return this.current;
  }

  /** The connection dropped (or the account logged out). */
  async disconnected() {
    await this.load();
    if (this.downAt === null) this.downAt = this.now();
  }

  async beat() {
    if (this.downAt !== null) return;
    await this.load();
    this.state.heartbeat = this.now();
    await this.save();
  }

  /** The replay after a connect: ``runs`` per thread type, each { oldest, exhausted }. */
  async replayed(runs, first = false) {
    const covers = (run, from) => Boolean(run && (run.exhausted || (run.oldest !== null && run.oldest <= from)));
    if (first && this.state.tracking_since !== null) {
      // The first replay ever: coverage reaches back as far as the replay did, when it ran to its end.
      const oldest = Math.min(...runs.map((r) => r?.oldest ?? Infinity));
      if (runs.every((r) => r?.exhausted) && Number.isFinite(oldest)) this.state.tracking_since = Math.min(this.state.tracking_since, oldest);
    }
    if (this.current && runs.every((run) => covers(run, this.current.from))) this.current.recovered = true;
    await this.save();
  }

  /** Coverage of a window (ms; null = open): complete when no unrecovered gap touches it and it
   * starts after coverage began. */
  status(from = null, to = null) {
    const since = this.state.tracking_since;
    const open = this.downAt !== null ? [{ from: this.downAt, to: this.now(), recovered: false }] : [];
    const gaps = [...this.state.gaps, ...open].filter(
      (g) => !g.recovered && (to === null || g.from <= to) && (from === null || g.to >= from),
    );
    const before = since === null || (from !== null ? from < since : false);
    return {
      complete: !before && gaps.length === 0,
      connected: this.downAt === null && since !== null,
      tracking_since: since === null ? null : new Date(since).toISOString(),
      gaps: gaps.slice(-MAX_REPORTED).map((g) => ({ from: new Date(g.from).toISOString(), to: new Date(g.to).toISOString() })),
    };
  }
}
