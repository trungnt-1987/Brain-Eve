// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Sound that only the browser holds: the list and the page of a deleted meeting lead to it (v0.1.30).
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

import '../../i18n';
import i18n from '../../i18n';
import { answerConfirm, jsonResponse, routedFetch } from '../../test-utils';
import { currentLive, startLive } from './live';
import { MeetingsPage } from './MeetingsPage';
import type { Meeting } from './api';
import type { Piece } from './pieces';

const GONE = 'd'.repeat(32);
let kept: Piece[];
vi.mock('./pieces', () => ({
  keep: (piece: Piece) => {
    kept.push(piece);
    return Promise.resolve();
  },
  forget: () => Promise.resolve(),
  tidy: () => Promise.resolve(),
  heads: () => Promise.resolve([]),
  waiting: (id: string) => Promise.resolve(kept.filter((p) => p.meeting === id)),
  leftIn: () => Promise.resolve([...new Set(kept.map((p) => p.meeting))]),
  forgetAll: (id: string) => {
    kept = kept.filter((p) => p.meeting !== id);
    return Promise.resolve();
  },
}));

beforeEach(async () => {
  await i18n.changeLanguage('vi');
  kept = [{ meeting: GONE, take: 1, seq: 0, ms: 5000, data: new Blob(['tiếng'], { type: 'audio/webm' }) }];
  vi.stubGlobal(
    'fetch',
    routedFetch({
      'GET /api/meetings': () => jsonResponse(200, { meetings: [], limits: { max_minutes: 180, max_upload_bytes: 1, max_part_bytes: 1, audio_days: 30 } }),
      [`GET /api/meetings/${GONE}`]: () => jsonResponse(404, { error: { code: 'not_found', message: 'x', details: {} } }),
      [`POST /api/meetings/${GONE}/takes`]: () => jsonResponse(201, { take: 2 }),
      [`PUT /api/meetings/${GONE}/takes/2/parts/0`]: () => jsonResponse(404, { error: { code: 'not_found', message: 'x', details: {} } }),
      'GET /api/meeting-members': () => jsonResponse(200, []),
      'GET /api/projects': () => jsonResponse(200, []),
    }).fn,
  );
});

afterEach(() => vi.unstubAllGlobals());

it('leads from the list to what a deleted meeting left in the browser', async () => {
  render(
    <MemoryRouter initialEntries={['/meetings']}>
      <Routes>
        <Route path="meetings/*" element={<MeetingsPage />} />
      </Routes>
    </MemoryRouter>,
  );
  expect(await screen.findByText(/còn giữ ghi âm chưa gửi được: cuộc họp đã xoá/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole('link', { name: 'Mở để tải về' }));
  expect(await screen.findByText(/chỉ có trên trình duyệt này/)).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /Tải về/ })).toBeInTheDocument();
  answerConfirm(true);
  await userEvent.click(screen.getByRole('button', { name: 'Bỏ phần này' }));
  await waitFor(() => expect(screen.queryByText(/chỉ có trên trình duyệt này/)).not.toBeInTheDocument());
  expect(kept).toEqual([]);
});

it('never says that nothing is left', async () => {
  kept = kept.map((p) => ({ ...p, ms: 240 }));
  render(
    <MemoryRouter initialEntries={[`/meetings/${GONE}`]}>
      <Routes>
        <Route path="meetings/*" element={<MeetingsPage />} />
      </Routes>
    </MemoryRouter>,
  );
  expect(await screen.findByText(/00:00:01/)).toBeInTheDocument();
  expect(screen.queryByText(/00:00:00/)).not.toBeInTheDocument();
});

it('lets go of a recording whose meeting was deleted elsewhere, with what was not sent', async () => {
  kept = [];
  class Recorder extends EventTarget {
    static isTypeSupported = () => true;
    state = 'inactive';
    ondataavailable: ((event: { data: Blob }) => void) | null = null;
    start() {
      this.state = 'recording';
      queueMicrotask(() => this.ondataavailable?.({ data: new Blob(['một']) }));
    }
    stop() {
      this.state = 'inactive';
      this.dispatchEvent(new Event('stop'));
    }
  }
  vi.stubGlobal('MediaRecorder', Recorder);
  const track = Object.assign(new EventTarget(), { label: 'Micro', stop: vi.fn() });
  const stream = { getTracks: () => [track], getAudioTracks: () => [track] } as unknown as MediaStream;
  await startLive({ id: GONE, duration_ms: 0, marks: [] } as unknown as Meeting, stream, 180).catch(() => undefined);
  await waitFor(() => expect(currentLive()?.over).toBe(true));
  expect(track.stop).toHaveBeenCalled();
  render(
    <MemoryRouter initialEntries={['/meetings/new']}>
      <Routes>
        <Route path="meetings/*" element={<MeetingsPage />} />
      </Routes>
    </MemoryRouter>,
  );
  await userEvent.click(await screen.findByRole('checkbox'));
  expect(screen.getByRole('button', { name: 'Bắt đầu ghi' })).toBeEnabled();
  expect(screen.queryByText(/đang được ghi/)).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('link', { name: 'Quay lại danh sách' }));
  await userEvent.click(await screen.findByRole('link', { name: 'Mở để tải về' }));
  expect(await screen.findByRole('button', { name: /Tải về/ })).toBeInTheDocument();
  answerConfirm(true);
  await userEvent.click(screen.getByRole('button', { name: 'Bỏ phần này' }));
  await waitFor(() => expect(currentLive()).toBeNull());
  expect(kept).toEqual([]);
});
