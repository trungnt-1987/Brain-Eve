// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ApiError, brainPath, currentBrain, request, setBrain } from './api';
import i18n from './i18n';
import { brainInPath, withoutBrain } from './brains/api';

afterEach(() => setBrain(null));

describe('brainPath', () => {
  it('leaves paths alone before a Brain is chosen', () => {
    expect(currentBrain()).toBeNull();
    expect(brainPath('/api/notes')).toBe('/api/notes');
  });

  it('puts the Brain in front of its own API and socket paths', () => {
    setBrain('main0001');
    expect(brainPath('/api/notes')).toBe('/api/b/main0001/notes');
    expect(brainPath('/api/notes?q=vlan')).toBe('/api/b/main0001/notes?q=vlan');
    expect(brainPath('/api/inbox/stream')).toBe('/api/b/main0001/inbox/stream');
    expect(brainPath('/ws/chat')).toBe('/ws/b/main0001/chat');
  });

  it('keeps the shared API groups and paths that already name a Brain', () => {
    setBrain('main0001');
    for (const path of ['/api/auth/session', '/api/brains', '/api/brains/order', '/api/models', '/api/push/key', '/api/health', '/api/backup', '/api/backup/download/x'])
      expect(brainPath(path)).toBe(path);
    expect(brainPath('/api/b/work0002/notes')).toBe('/api/b/work0002/notes');
    // A name that only starts like a shared group is still the Brain's.
    expect(brainPath('/api/authors')).toBe('/api/b/main0001/authors');
    expect(brainPath('/webhooks/in/x')).toBe('/webhooks/in/x');
  });

  it('refuses an id that is not one', () => {
    expect(() => setBrain('../etc')).toThrow();
    expect(() => setBrain('MAIN0001')).toThrow();
    expect(currentBrain()).toBeNull();
  });
});

describe('Brain in the page path', () => {
  it('reads and drops the /b/<id> part', () => {
    expect(brainInPath('/b/main0001/chat')).toBe('main0001');
    expect(brainInPath('/b/main0001')).toBe('main0001');
    expect(brainInPath('/b/main00012/chat')).toBeNull();
    expect(brainInPath('/chat')).toBeNull();
    expect(withoutBrain('/b/main0001/chat')).toBe('/chat');
    expect(withoutBrain('/b/main0001')).toBe('/');
    expect(withoutBrain('/chat')).toBe('/chat');
  });
});

describe('request: too many requests (v0.1.6)', () => {
  it('reads once more after the wait the server asked for; a write is never repeated', async () => {
    const { vi } = await import('vitest');
    vi.useFakeTimers();
    const limited = () =>
      new Response(JSON.stringify({ error: { code: 'rate_limited', message: 'too many requests' } }), {
        status: 429,
        headers: { 'Retry-After': '2', 'Content-Type': 'application/json' },
      });
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(limited())
      .mockResolvedValueOnce(new Response(JSON.stringify({ ok: 1 }), { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    const { request } = await import('./api');
    const read = request<{ ok: number }>('GET', '/api/agents');
    await vi.advanceTimersByTimeAsync(2100);
    expect(await read).toEqual({ ok: 1 });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    fetchMock.mockReset().mockResolvedValue(limited());
    await expect(request('POST', '/api/agents', {})).rejects.toMatchObject({ status: 429 });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });
});

describe('an answer that is not Eve\'s own', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('still gives a message: the HTTP code, and who sent it when it is the tunnel', async () => {
    // HTTP/2 has no status text, so the message used to be empty (v0.1.23).
    const page = new Response('<html>timeout</html>', {
      status: 524,
      statusText: '',
      headers: { server: 'cloudflare', 'content-type': 'text/html' },
    });
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(page));
    const error = await request('POST', '/api/chatbots-accounts', {}).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).message).toBe('HTTP 524 (Cloudflare)');
  });

  it('says in the language of the page that Eve is restarting when the proxy finds nobody behind it', async () => {
    const failure = async (response: Response) => {
      vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response));
      return ((await request('POST', '/api/meetings', {}).catch((e: unknown) => e)) as ApiError).message;
    };
    const bad = () => new Response('<html>502</html>', { status: 502, statusText: 'Bad Gateway', headers: { 'content-type': 'text/html' } });
    const before = i18n.language;
    await i18n.changeLanguage('vi');
    expect(await failure(bad())).toBe('Eve đang khởi động lại, chờ một chút');
    await i18n.changeLanguage('en');
    expect(await failure(bad())).toBe('Eve is restarting, wait a moment');
    await i18n.changeLanguage(before);
    // An answer of Eve's own keeps its words.
    const own = new Response(JSON.stringify({ error: { code: 'provider_unavailable', message: 'no key' } }), { status: 503 });
    expect(await failure(own)).toBe('no key');
  });
});
