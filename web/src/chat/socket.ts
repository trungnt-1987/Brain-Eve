// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// WebSocket client for /ws/chat. The first frame proves the session's CSRF token; the
// cookie alone is not enough because browsers send it on cross-site WebSocket handshakes.
import { brainPath, type ChatAttachment, type ContextNote, notifyAuth, type Reroute } from '../api';
import type { PlanItem } from './PlanCard';

export type ServerEvent =
  | { type: 'ready'; default_provider: string }
  | { type: 'pong' }
  | {
      type: 'start';
      conversation_id: string;
      title: string;
      user_message_id: number;
      /** The chat's own card; null: it follows the order of use. */
      provider: string | null;
      model: string | null;
      /** The card that answers first (EVE-100). */
      answering?: string | null;
    }
  | ({ type: 'reroute' } & Reroute)
  | { type: 'compacting' }
  | { type: 'delta'; text: string }
  /** A passing note: ``steer_open`` (more words may go into this answer), ``reconnecting``,
   * ``https`` (ChatGPT through Codex, v0.0.3 Đợt 5). */
  | { type: 'notice'; code: string }
  /** Words added mid-answer reached the model; stored as the owner's message. */
  | { type: 'steered'; text: string; message_id: number }
  /** Words the answer could not take: the page sends them as the next message. */
  | { type: 'steer_refused'; reason: string; text: string }
  | { type: 'steer_left'; texts: string[] }
  | {
      type: 'tool_call';
      id?: string;
      name: string;
      level?: ToolLevel | null;
      source?: string | null;
      /** The checklist of "Kế hoạch việc dài" (eve_plan). */
      plan?: PlanItem[];
    }
  | {
      type: 'tool_confirm';
      id: string;
      tool: string;
      description: string;
      level: ToolLevel;
      source: string;
      arguments: string;
      max_minutes: number;
      /** Set when the connected service itself asks (Google); `arguments` is then its preview. */
      service?: string;
      /** The chat has read web or outside content: the owner is told to look twice. */
      untrusted?: boolean;
    }
  | {
      type: 'tool_result';
      id: string;
      name: string;
      status: 'ok' | 'error' | 'denied' | 'timeout' | 'cancelled' | 'stopped';
      preview: string;
    }
  | { type: 'context'; items: ContextNote[] }
  | { type: 'help'; items: { file: string; title: string; headings: string[] }[] }
  /** A workflow run in a workflow chat: its steps, then each step as it runs (v0.0.3 A8). */
  | {
      type: 'workflow';
      event: 'start';
      run_id: string;
      number: number;
      steps: { i: number; agent: string; agent_name: string }[];
    }
  | {
      type: 'workflow';
      event: 'step';
      i: number;
      status: 'running' | 'done' | 'error';
      agent_name?: string;
      error?: string;
      verified?: boolean | null;
      attempts?: number;
    }
  /** A tool changed something; "Hoàn tác" shows once the answer is stored (v0.0.3 B3). */
  | { type: 'receipt'; id: string; tool: string; label: string; link?: { title: string; url: string } | null }
  /** A picture a tool drew for this answer (5D). */
  | { type: 'image'; id: string; image: ChatAttachment }
  /** The answer claims a memory change that no tool made (v0.0.3 Đợt 5, L43). */
  | { type: 'memory_claim'; text: string }
  | {
      type: 'sources';
      sources: { document_id: string; name: string; kind: 'file' | 'note'; parts: number[] }[];
    }
  | {
      type: 'memory_saved';
      status: 'saved' | 'proposed';
      id: string;
      text: string;
      project_id: string;
    }
  | {
      type: 'done';
      conversation_id: string;
      message_id: number;
      status: 'complete' | 'cancelled';
      stop_reason: string;
      /** The card that answered. */
      provider?: string;
      model: string;
      usage: { input_tokens: number; output_tokens: number; estimated: boolean };
      goal?: GoalVerdict;
    }
  /** ``local``: the chat's local card did not answer; it is never left by itself (B2). */
  | {
      type: 'error';
      code: string;
      message: string;
      local?: string;
      /** A card's failure (M12): its kind, the provider's own reason (masked), the HTTP status. */
      kind?: string;
      detail?: string;
      status?: number;
    };

export type ToolLevel = 'readonly' | 'safe' | 'full';
export type ToolMode = 'off' | ToolLevel;

export type ConnectionState = 'connecting' | 'open' | 'closed';

export interface SendFrame {
  text: string;
  conversation_id?: string;
  /** The chat's own card; '' makes the chat follow the order of the Models page (EVE-100). */
  provider?: string;
  /** Model chosen under the chat box; an empty string goes back to the provider's default. */
  model?: string;
  /** Thinking level of the Effort slider; only sent for providers that take one. */
  effort?: 'off' | 'low' | 'medium' | 'high' | 'xhigh' | 'ultra';
  tool_mode?: ToolMode;
  /** Start the new chat inside this project (ignored when conversation_id is set). */
  project_id?: string;
  /** Delete this question of the chat and everything after it first (edit a question). */
  replace_from?: number;
  /** Vault path of a Second Brain note attached to this question (M9 PR5, N7). */
  note?: string;
  /** Files staged with "+" > Đính kèm tệp, read as data with this question (v0.0.3). */
  attachments?: string[];
  /** A new chat of this assistant, workflow or Eve Core (Trợ lý page). */
  persona?: string;
  /** "/plan": this turn only reads and answers with a plan (v0.1.0). */
  plan?: boolean;
  /** "/goal": this turn is one round of working toward the goal (v0.1.0). */
  goal?: { text: string; round: number };
}

/** What the server decided after a round of "/goal": the page sends the next round only when
 * ``next`` is true. */
export interface GoalVerdict {
  round: number;
  state: 'done' | 'continue' | 'blocked' | 'ask' | 'unclear';
  note: string;
  next: boolean;
  reason?: 'done' | 'blocked' | 'ask' | 'max_rounds' | 'no_progress' | 'unclear';
}

export function socketUrl(location: Location = window.location): string {
  const scheme = location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${scheme}//${location.host}${brainPath('/ws/chat')}`;
}

/** Keeps one connection open and reconnects with backoff (1 s .. 30 s). */
export class ChatSocket {
  private ws: WebSocket | null = null;
  private retry = 0;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private stopped = false;

  constructor(
    private readonly csrf: () => string | null,
    private readonly onEvent: (event: ServerEvent) => void,
    private readonly onState: (state: ConnectionState, code?: number) => void,
    private readonly url: string = socketUrl(),
  ) {}

  connect(): void {
    this.stopped = false;
    this.onState('connecting');
    const ws = new WebSocket(this.url);
    this.ws = ws;
    ws.onopen = () => {
      ws.send(JSON.stringify({ type: 'hello', csrf: this.csrf() ?? '' }));
    };
    ws.onmessage = (message: MessageEvent<string>) => {
      let event: ServerEvent;
      try {
        event = JSON.parse(message.data) as ServerEvent;
      } catch {
        return;
      }
      if (event.type === 'ready') {
        this.retry = 0;
        this.onState('open');
      }
      this.onEvent(event);
    };
    ws.onclose = (close: CloseEvent) => {
      this.ws = null;
      this.onState('closed', close.code);
      // 1008 = refused (bad origin / CSRF), 4401 = session ended, 4423 = session locked:
      // do not hammer the server.
      if (close.code === 4423) notifyAuth('locked');
      if (close.code === 4401) notifyAuth('ended');
      if (this.stopped || close.code === 1008 || close.code === 4401 || close.code === 4423) return;
      const delay = Math.min(30_000, 1000 * 2 ** this.retry);
      this.retry += 1;
      this.timer = setTimeout(() => this.connect(), delay);
    };
  }

  send(frame: SendFrame): boolean {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return false;
    this.ws.send(JSON.stringify({ type: 'send', ...frame }));
    return true;
  }

  /** Add words to the answer that is running (only after ``notice`` steer_open). */
  steer(text: string, conversationId: string): boolean {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return false;
    this.ws.send(JSON.stringify({ type: 'steer', text, conversation_id: conversationId }));
    return true;
  }

  /** Answer a tool_confirm prompt. minutes > 0 allows the same tool in this chat for a while. */
  confirm(id: string, approve: boolean, minutes = 0): void {
    this.ws?.send(JSON.stringify({ type: 'confirm', id, approve, minutes }));
  }

  cancel(): void {
    this.ws?.send(JSON.stringify({ type: 'cancel' }));
  }

  close(): void {
    this.stopped = true;
    if (this.timer) clearTimeout(this.timer);
    this.ws?.close();
    this.ws = null;
  }
}
