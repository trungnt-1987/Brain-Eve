// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone, PhoneScreen } from '../../test-phone';
import { answerConfirm, jsonResponse, routedFetch } from '../../test-utils';
import { MicButton } from './MicButton';
import { ReadAloud } from './ReadAloud';
import { parts, plainText, stopSpeaking } from './speaker';
import { resetVoiceCache, type VoiceInfo } from './voiceApi';
import { VoiceSection } from './VoiceSection';

const INFO: VoiceInfo = {
  settings: {
    ears: ['chatgpt', 'openai', 'groq', 'gemini'],
    language: 'vi',
    tidy: false,
    reader: 'browser',
    browser_voice: '',
    fpt_voice: 'banmai',
    fpt_speed: 0,
    piper_voice: '',
    rate: 1,
    auto_read: false,
  },
  ears: ['openai'],
  fpt_key: false,
  fpt_hint: null,
  fpt_voices: ['banmai', 'leminh'],
  piper_voices: ['vi_VN-vais1000-medium'],
  max_seconds: 300,
};

let fetchMock: ReturnType<typeof routedFetch>;
let saved: VoiceInfo;

beforeEach(async () => {
  saved = structuredClone(INFO);
  fetchMock = routedFetch({
    'GET /api/voice': () => jsonResponse(200, saved),
    'PUT /api/voice/settings': (init) => {
      saved = { ...saved, settings: JSON.parse(String(init?.body)) };
      return jsonResponse(200, saved);
    },
    'PUT /api/voice/fpt-key': () => {
      saved = { ...saved, fpt_key: true, fpt_hint: '5678' };
      return jsonResponse(200, saved);
    },
    'POST /api/voice/transcribe': () => jsonResponse(200, { text: 'Nhắc tôi gọi điện lúc 3 giờ', card: 'openai' }),
  });
  vi.stubGlobal('fetch', fetchMock.fn);
  setCsrfToken('tok');
  resetVoiceCache();
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  stopSpeaking();
  vi.unstubAllGlobals();
});

function calls(method: string, path: string) {
  return fetchMock.fn.mock.calls.filter(([url, init]) => String(url).endsWith(path) && (init?.method ?? 'GET') === method);
}

describe('speaker text', () => {
  it('leaves code, links and marks out and cuts long text after sentences', () => {
    const text = plainText('# Kết quả\n\n**Xong** rồi, xem [báo cáo](https://x.vn).\n\n```js\nalert(1)\n```');
    expect(text).not.toMatch(/alert|https|\*|#/);
    expect(text).toContain('báo cáo');
    const long = 'Câu một rất dài. '.repeat(40);
    const cut = parts(long, 200);
    expect(cut.every((p) => p.length <= 200)).toBe(true);
    expect(cut.every((p) => p.endsWith('.'))).toBe(true);
    expect(cut.join(' ').replace(/\s+/g, ' ')).toBe(long.trim());
  });
});

describe('VoiceSection', () => {
  it('shows the services in order, saves a change and keeps the FPT.AI voice until a key is saved', async () => {
    render(
      <MemoryRouter>
        <VoiceSection />
      </MemoryRouter>,
    );
    const user = userEvent.setup();
    expect(await screen.findByRole('heading', { name: 'Giọng nói' })).toBeInTheDocument();
    const boxes = screen.getAllByRole('checkbox');
    expect(boxes.map((b) => b.closest('label')?.textContent)).toEqual([
      'ChatGPT (đăng nhập)',
      'OpenAI (API key)',
      'Groq (API key)',
      'Google Gemini (API key)',
    ]);
    expect(screen.getAllByText('Đã kết nối')).toHaveLength(1);

    await user.click(within(screen.getByRole('radiogroup', { name: 'Sửa câu sau khi nghe' })).getByRole('radio', { name: 'Bật' }));
    await waitFor(() => expect(calls('PUT', '/api/voice/settings')).toHaveLength(1));
    expect(saved.settings.tidy).toBe(true);

    // FPT.AI needs its key first: nothing is saved.
    await user.click(screen.getByRole('radio', { name: 'FPT.AI' }));
    expect(await screen.findByText('Thêm khoá FPT.AI trước khi chọn giọng này.')).toBeInTheDocument();
    expect(calls('PUT', '/api/voice/settings')).toHaveLength(1);

    await user.type(screen.getByPlaceholderText('Dán khoá API'), 'abcdEFGH12345678');
    await user.click(screen.getByRole('button', { name: 'Lưu khoá' }));
    expect(await screen.findByText('Đã lưu khoá, kết thúc bằng 5678')).toBeInTheDocument();
    await user.click(screen.getByRole('radio', { name: 'FPT.AI' }));
    await waitFor(() => expect(saved.settings.reader).toBe('fpt'));
    expect(screen.getByRole('combobox', { name: 'Giọng FPT.AI' })).toBeInTheDocument();
  });
});

describe('VoiceSection on a phone (v0.1.29)', () => {
  it('chooses a voice in a sheet; a key that was dropped is not kept', async () => {
    asPhone();
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <PhoneScreen title="Giọng nói">
          <VoiceSection />
        </PhoneScreen>
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole('button', { name: /^Giọng trên thiết bị này/ }));
    const list = screen.getByRole('dialog', { name: 'Giọng trên thiết bị này' });
    expect(within(list).getByRole('button', { name: 'Giọng tiếng Việt mặc định' })).toHaveAttribute('aria-pressed', 'true');
    await user.keyboard('{Escape}');

    const key = () => screen.getByPlaceholderText('Dán khoá API');
    await user.click(screen.getByRole('button', { name: /^Khoá API FPT\.AI/ }));
    await user.type(key(), 'dang-go');
    await user.click(screen.getByRole('button', { name: 'Lưu khoá' }));
    expect(screen.getByText(/^Khoá không hợp lệ/)).toBeInTheDocument();
    answerConfirm(false);
    await user.keyboard('{Escape}');
    expect(key()).toHaveValue('dang-go');
    answerConfirm(true);
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    await user.click(screen.getByRole('button', { name: /^Khoá API FPT\.AI/ }));
    expect(key()).toHaveValue('');
    // Nor what was said about it.
    expect(screen.queryByText(/^Khoá không hợp lệ/)).toBeNull();
  });
});

describe('ReadAloud', () => {
  it('reads an answer with the browser voice and stops when pressed again', async () => {
    const spoken: string[] = [];
    const synth = {
      speak: vi.fn((u: { text: string }) => spoken.push(u.text)),
      cancel: vi.fn(),
      getVoices: () => [{ name: 'Linh', lang: 'vi-VN' }],
    };
    vi.stubGlobal('speechSynthesis', synth);
    vi.stubGlobal(
      'SpeechSynthesisUtterance',
      class {
        text: string;
        lang = '';
        rate = 1;
        voice: unknown = null;
        onend: (() => void) | null = null;
        onerror: (() => void) | null = null;
        constructor(text: string) {
          this.text = text;
        }
      },
    );
    render(<ReadAloud id="msg-1" text={'**Xin chào**, đây là `câu trả lời`.'} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Đọc to' }));
    await waitFor(() => expect(spoken).toEqual(['Xin chào , đây là câu trả lời.']));
    const stop = await screen.findByRole('button', { name: 'Dừng đọc' });
    await user.click(stop);
    expect(synth.cancel).toHaveBeenCalled();
    expect(await screen.findByRole('button', { name: 'Đọc to' })).toBeInTheDocument();
  });
});

describe('MicButton', () => {
  it('records, sends the recording and puts the words in the box', async () => {
    const stopTrack = vi.fn();
    vi.stubGlobal('navigator', {
      ...navigator,
      mediaDevices: { getUserMedia: vi.fn(async () => ({ getTracks: () => [{ stop: stopTrack }] })) },
    });
    class FakeRecorder {
      static isTypeSupported = (t: string) => t === 'audio/webm;codecs=opus';
      mimeType = 'audio/webm;codecs=opus';
      state = 'inactive';
      ondataavailable: ((e: { data: Blob }) => void) | null = null;
      onstop: (() => void) | null = null;
      start() {
        this.state = 'recording';
      }
      stop() {
        this.state = 'inactive';
        this.ondataavailable?.({ data: new Blob(['sound'], { type: 'audio/webm' }) });
        this.onstop?.();
      }
    }
    vi.stubGlobal('MediaRecorder', FakeRecorder);
    const onText = vi.fn();
    render(<MicButton onText={onText} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Nói thay vì gõ' }));
    expect(await screen.findByText(/Đang ghi âm 0:00 \/ 5:00/)).toBeInTheDocument();
    await act(async () => {
      await user.click(screen.getByRole('button', { name: 'Dừng và chuyển thành chữ' }));
    });
    await waitFor(() => expect(onText).toHaveBeenCalledWith('Nhắc tôi gọi điện lúc 3 giờ'));
    expect(stopTrack).toHaveBeenCalled();
    const sent = calls('POST', '/api/voice/transcribe')[0]?.[1];
    expect((sent?.headers as Record<string, string>)['Content-Type']).toBe('audio/webm');
    expect((sent?.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok');
  });

  it('says how to allow the microphone when the browser has none', async () => {
    vi.stubGlobal('navigator', { ...navigator, mediaDevices: undefined });
    render(<MicButton onText={vi.fn()} />);
    await userEvent.setup().click(screen.getByRole('button', { name: 'Nói thay vì gõ' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('HTTPS');
  });
});
