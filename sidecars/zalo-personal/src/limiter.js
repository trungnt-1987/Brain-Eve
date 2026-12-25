// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Outgoing message pacing (risk R02: the not yet official client can get the account locked).
// At most one message every `minIntervalMs` (plus random jitter, like a person typing) and
// at most `maxPerHour` per rolling hour. Messages are queued, never sent in bursts.

export class SendLimiter {
  constructor({
    minIntervalMs = 3000,
    jitterMs = 1500,
    maxPerHour = 60,
    now = () => Date.now(),
    sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
    random = Math.random,
  } = {}) {
    this.minIntervalMs = minIntervalMs;
    this.jitterMs = jitterMs;
    this.maxPerHour = maxPerHour;
    this.now = now;
    this.sleep = sleep;
    this.random = random;
    this.sent = [];
    this.last = 0;
    this.chain = Promise.resolve();
  }

  /** Run `task` when pacing allows. Rejects with code "hourly_limit" when the cap is hit.
   * `capped: false` (a chatbot's reply, v0.0.3 Đợt 3 Q4: no caps for chatbots) keeps the pacing
   * but neither checks nor uses the hourly cap. */
  schedule(task, { capped = true } = {}) {
    const run = async () => {
      const hourAgo = this.now() - 3_600_000;
      this.sent = this.sent.filter((t) => t > hourAgo);
      if (capped && this.sent.length >= this.maxPerHour) {
        const error = new Error('hourly send limit reached');
        error.code = 'hourly_limit';
        throw error;
      }
      const wait =
        this.last + this.minIntervalMs + Math.floor(this.random() * this.jitterMs) - this.now();
      if (wait > 0) await this.sleep(wait);
      this.last = this.now();
      if (capped) this.sent.push(this.last);
      return task();
    };
    const result = this.chain.then(run, run);
    this.chain = result.catch(() => undefined);
    return result;
  }
}
