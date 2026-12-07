// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Đọc to" (v0.0.3 Đợt 5, 5E): one answer is read at a time, with the voice chosen in Cài đặt >
// Giọng nói. The browser's own voice runs here, nothing is sent anywhere; FPT.AI and Piper
// voices come from the server in parts, the next part fetched while one plays.
import { getVoice, speakOnServer, type VoiceSettings } from './voiceApi';

/** Longest part the server reads at once (the server takes 2000 characters). */
const SERVER_PART = 1500;
/** Browsers stop long utterances half way: the browser voice reads sentence by sentence. */
const BROWSER_PART = 220;

type Listener = (id: string | null) => void;

let current: string | null = null;
let stopper: (() => void) | null = null;
const listeners = new Set<Listener>();

function announce(id: string | null): void {
  current = id;
  listeners.forEach((fn) => fn(id));
}

export function onSpeaking(fn: Listener): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function speakingNow(): string | null {
  return current;
}

/** Text worth reading: code, links and Markdown marks left out. */
export function plainText(markdown: string): string {
  return markdown
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/`([^`]*)`/g, '$1')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/https?:\/\/\S+/g, ' ')
    .replace(/<!--[\s\S]*?-->/g, ' ')
    .replace(/^\s{0,3}(#{1,6}|>|[-*+]|\d+[.)])\s+/gm, '')
    .replace(/[*_~|#]+/g, ' ')
    .replace(/[ \t]+/g, ' ')
    .replace(/\n{2,}/g, '\n')
    .trim();
}

/** Parts of at most ``size`` characters, cut after a sentence where possible. */
export function parts(text: string, size: number): string[] {
  const out: string[] = [];
  let rest = text.trim();
  while (rest.length > size) {
    const window = rest.slice(0, size);
    const cut = Math.max(window.lastIndexOf('. '), window.lastIndexOf('\n'), window.lastIndexOf('? '), window.lastIndexOf('! '));
    const at = cut > size / 3 ? cut + 1 : Math.max(window.lastIndexOf(' '), size / 2);
    out.push(rest.slice(0, at).trim());
    rest = rest.slice(at).trim();
  }
  if (rest) out.push(rest);
  return out.filter((p) => /\w/u.test(p));
}

export function stopSpeaking(): void {
  const stop = stopper;
  stopper = null;
  stop?.();
  announce(null);
}

function browserVoice(settings: VoiceSettings): SpeechSynthesisVoice | null {
  const voices = window.speechSynthesis.getVoices();
  const named = settings.browser_voice ? voices.find((v) => v.name === settings.browser_voice) : undefined;
  return named ?? voices.find((v) => v.lang.toLowerCase().startsWith('vi')) ?? null;
}

export function browserCanSpeak(): boolean {
  return typeof window !== 'undefined' && 'speechSynthesis' in window && typeof SpeechSynthesisUtterance !== 'undefined';
}

function readInBrowser(id: string, text: string, settings: VoiceSettings): Promise<void> {
  return new Promise((resolve, reject) => {
    if (!browserCanSpeak()) {
      reject(new Error('no_browser_voice'));
      return;
    }
    const synth = window.speechSynthesis;
    const voice = browserVoice(settings);
    const chunks = parts(text, BROWSER_PART);
    let left = chunks.length;
    stopper = () => {
      synth.cancel();
      resolve();
    };
    synth.cancel();
    for (const chunk of chunks) {
      const utterance = new SpeechSynthesisUtterance(chunk);
      utterance.lang = voice?.lang ?? (settings.language === 'en' ? 'en-US' : 'vi-VN');
      if (voice) utterance.voice = voice;
      utterance.rate = settings.rate;
      utterance.onend = () => {
        left -= 1;
        if (left === 0 && current === id) {
          stopper = null;
          resolve();
        }
      };
      utterance.onerror = () => {
        if (current === id) {
          stopper = null;
          resolve();
        }
      };
      synth.speak(utterance);
    }
  });
}

async function readOnServer(id: string, text: string): Promise<void> {
  const controller = new AbortController();
  const audio = new Audio();
  let stopped = false;
  stopper = () => {
    stopped = true;
    controller.abort();
    audio.pause();
  };
  const chunks = parts(text, SERVER_PART);
  let next: Promise<Blob> | null = chunks[0] ? speakOnServer(chunks[0], controller.signal) : null;
  for (let i = 0; i < chunks.length && !stopped; i++) {
    const blob = await (next as Promise<Blob>);
    const following = chunks[i + 1];
    next = following ? speakOnServer(following, controller.signal) : null;
    // A part not played (stopped) must not leave its request unhandled.
    next?.catch(() => undefined);
    if (stopped || current !== id) break;
    const url = URL.createObjectURL(blob);
    try {
      audio.src = url;
      await new Promise<void>((resolve, reject) => {
        audio.onended = () => resolve();
        audio.onpause = () => resolve();
        audio.onerror = () => reject(new Error('audio'));
        audio.play().catch(reject);
      });
    } finally {
      URL.revokeObjectURL(url);
    }
  }
}

/** Read one message aloud; pressing again on the same message stops it. */
export async function speak(id: string, markdown: string): Promise<void> {
  if (current === id) {
    stopSpeaking();
    return;
  }
  stopSpeaking();
  const text = plainText(markdown);
  if (!text) return;
  announce(id);
  try {
    const { settings } = await getVoice();
    if (settings.reader === 'browser') await readInBrowser(id, text, settings);
    else await readOnServer(id, text);
  } finally {
    if (current === id) {
      stopper = null;
      announce(null);
    }
  }
}

/** Read a new answer by itself when "Tự đọc câu trả lời mới" is on; errors stay quiet. */
export async function autoRead(id: string, markdown: string): Promise<void> {
  try {
    const { settings } = await getVoice();
    if (!settings.auto_read) return;
    await speak(id, markdown);
  } catch {
    // Pressing "Đọc to" shows why; an answer read by itself does not interrupt.
  }
}
