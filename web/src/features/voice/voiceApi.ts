// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Calls of Cài đặt > Giọng nói, the microphone of the chat box and "Đọc to" (v0.0.3 Đợt 5, 5E).
import { request, requestAudio, requestBytes } from '../../api';

export type Ear = 'chatgpt' | 'openai' | 'groq' | 'gemini';
export type Reader = 'browser' | 'fpt' | 'piper';

export interface VoiceSettings {
  ears: Ear[];
  language: 'vi' | 'en' | '';
  tidy: boolean;
  reader: Reader;
  browser_voice: string;
  fpt_voice: string;
  fpt_speed: number;
  piper_voice: string;
  rate: number;
  auto_read: boolean;
}

export interface VoiceInfo {
  settings: VoiceSettings;
  /** Speech-to-text cards connected now, in the order they are tried. */
  ears: Ear[];
  fpt_key: boolean;
  fpt_hint: string | null;
  fpt_voices: string[];
  piper_voices: string[];
  max_seconds: number;
}

export const EARS: readonly Ear[] = ['chatgpt', 'openai', 'groq', 'gemini'];

let cached: Promise<VoiceInfo> | null = null;
const listeners = new Set<(info: VoiceInfo) => void>();

/** The voice settings, read once per page load and shared by every screen. */
export function getVoice(fresh = false): Promise<VoiceInfo> {
  if (!cached || fresh) {
    cached = request<VoiceInfo>('GET', '/api/voice');
    cached.catch(() => {
      cached = null;
    });
  }
  return cached;
}

function adopt(info: VoiceInfo): VoiceInfo {
  cached = Promise.resolve(info);
  listeners.forEach((fn) => fn(info));
  return info;
}

export function onVoiceChange(fn: (info: VoiceInfo) => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export async function saveVoice(settings: VoiceSettings): Promise<VoiceInfo> {
  return adopt(await request<VoiceInfo>('PUT', '/api/voice/settings', settings));
}

export async function setFptKey(value: string): Promise<VoiceInfo> {
  return adopt(await request<VoiceInfo>('PUT', '/api/voice/fpt-key', { value }));
}

export async function clearFptKey(): Promise<VoiceInfo> {
  return adopt(await request<VoiceInfo>('DELETE', '/api/voice/fpt-key'));
}

export function transcribe(audio: Blob, signal?: AbortSignal): Promise<{ text: string; card: Ear }> {
  return requestBytes('POST', '/api/voice/transcribe', audio, signal, audio.type || 'audio/webm');
}

export function speakOnServer(text: string, signal?: AbortSignal): Promise<Blob> {
  return requestAudio('/api/voice/speak', { text }, signal);
}

/** For tests: forget the shared copy. */
export function resetVoiceCache(): void {
  cached = null;
}
