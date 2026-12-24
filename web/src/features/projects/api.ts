// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for /api/projects (EVE-095/096): projects, instructions, memory and documents.
import { ApiError, brainPath, type Conversation, currentCsrfToken, notifyAuth, request } from '../../api';
import { follow } from '../../sending';

export type ToolModeSetting = 'off' | 'readonly' | 'safe' | 'full';
export type SourceKind = 'server' | 'gdrive' | 'onedrive';
export type SourceAccess = 'read' | 'readwrite' | 'full';
export type ProjectView = 'active' | 'archived' | 'trash';

export interface Project {
  id: string;
  name: string;
  description: string;
  icon: string;
  color: string;
  folder: string;
  pinned: boolean;
  archived: boolean;
  deleted_at: string | null;
  purge_at: string | null;
  provider: string | null;
  model: string | null;
  /** Effort of the project's own card; null: the card's own level (EVE-100, D1). */
  effort?: string | null;
  tool_mode: ToolModeSetting | null;
  memory_only: boolean;
  source_kind: SourceKind;
  source_access: SourceAccess;
  source_remote: string | null;
  chats: number;
  documents: number;
  created_at: string;
  updated_at: string;
}

export interface ProjectsMeta {
  icons: string[];
  colors: string[];
  tool_modes: ToolModeSetting[];
  source_kinds: SourceKind[];
  source_access: SourceAccess[];
  drive_available: boolean;
  file_types: string[];
  max_file_bytes: number;
  trash_days: number;
}

export interface ProjectPatch {
  name?: string;
  description?: string;
  icon?: string;
  color?: string;
  pinned?: boolean;
  archived?: boolean;
  provider?: string | null;
  model?: string | null;
  effort?: string | null;
  tool_mode?: ToolModeSetting | null;
  memory_only?: boolean;
  source_kind?: SourceKind;
  source_access?: SourceAccess;
}

export interface Instructions {
  body: string;
  content_hash: string;
}

export interface ProjectMemory {
  id: string;
  text: string;
  /** "owner" when written by hand, "eve" when Eve saved it during a conversation. */
  source: string;
  conversation_id: string | null;
  created_at: string;
  content_hash: string;
}

export interface ProjectDocument {
  id: string;
  kind: 'file' | 'note';
  name: string;
  note_path: string | null;
  file_type: string;
  size_bytes: number;
  summary: string;
  chars: number;
  status: 'ready' | 'error' | 'missing' | string;
  created_at: string;
}

/** A document used for one answer (message meta and the `sources` socket event). */
export interface SourceRef {
  document_id: string;
  name: string;
  kind: 'file' | 'note';
  parts: number[];
}

/** A memory saved during one answer (message meta and the `memory_saved` socket event). */
export interface SavedMemory {
  status: 'saved' | 'proposed';
  id: string;
  text: string;
}

const base = (id: string) => `/api/projects/${encodeURIComponent(id)}`;

export const projectsMeta = () => request<ProjectsMeta>('GET', '/api/projects/meta');
export const listProjects = (view: ProjectView = 'active') =>
  request<Project[]>('GET', `/api/projects?view=${view}`);
export const createProject = (input: { name: string; description?: string; icon?: string; color?: string }) =>
  request<Project>('POST', '/api/projects', input);
export const getProject = (id: string) => request<Project>('GET', base(id));
export const patchProject = (id: string, patch: ProjectPatch) => request<Project>('PATCH', base(id), patch);
/** ``detachPersona`` (``agent:<slug>``): that assistant's chats leave the project in the same
 * step, on the server, only once the code is right (QA W1). */
export const trashProject = (id: string, code: string, detachPersona?: string) =>
  request<Project>('POST', `${base(id)}/trash`, detachPersona ? { code, detach_persona: detachPersona } : { code });
export const restoreProject = (id: string) => request<Project>('POST', `${base(id)}/restore`);

export const getInstructions = (id: string) => request<Instructions>('GET', `${base(id)}/instructions`);
export const saveInstructions = (id: string, body: string, contentHash: string) =>
  request<Instructions>('PUT', `${base(id)}/instructions`, { body, content_hash: contentHash });

export const listMemories = (id: string) => request<ProjectMemory[]>('GET', `${base(id)}/memories`);
export const addMemory = (id: string, text: string) =>
  request<ProjectMemory>('POST', `${base(id)}/memories`, { text });
export const editMemory = (id: string, memoryId: string, text: string, contentHash: string) =>
  request<ProjectMemory>('PUT', `${base(id)}/memories/${encodeURIComponent(memoryId)}`, {
    text,
    content_hash: contentHash,
  });
export const deleteMemory = (id: string, memoryId: string) =>
  request<undefined>('DELETE', `${base(id)}/memories/${encodeURIComponent(memoryId)}`);

export const listDocuments = (id: string) => request<ProjectDocument[]>('GET', `${base(id)}/documents`);
export const linkNote = (id: string, path: string) =>
  request<ProjectDocument>('POST', `${base(id)}/documents/notes`, { path });
export const addGoogleDocument = (id: string, url: string) =>
  request<ProjectDocument>('POST', `${base(id)}/documents/google`, { url });
export const patchDocument = (id: string, documentId: string, summary: string) =>
  request<ProjectDocument>('PATCH', `${base(id)}/documents/${encodeURIComponent(documentId)}`, { summary });
export const deleteDocument = (id: string, documentId: string) =>
  request<undefined>('DELETE', `${base(id)}/documents/${encodeURIComponent(documentId)}`);

/** Upload one file as the raw request body (the server never parses multipart forms). */
export const uploadDocument = (id: string, file: File): Promise<ProjectDocument> => follow(upload(id, file));

async function upload(id: string, file: File): Promise<ProjectDocument> {
  const headers: Record<string, string> = {
    Accept: 'application/json',
    'Content-Type': 'application/octet-stream',
  };
  const token = currentCsrfToken();
  if (token) headers['X-CSRF-Token'] = token;
  const response = await fetch(brainPath(`${base(id)}/documents?name=${encodeURIComponent(file.name)}`), {
    method: 'POST',
    headers,
    credentials: 'same-origin',
    body: file,
  });
  if (!response.ok) {
    let code = 'http_error';
    let message = response.statusText || `HTTP ${response.status}`;
    let details: Record<string, unknown> = {};
    try {
      const data = (await response.json()) as {
        error?: { code?: string; message?: string; details?: Record<string, unknown> };
      };
      code = data.error?.code ?? code;
      message = data.error?.message || message;
      details = data.error?.details ?? details;
    } catch {
      // body was not JSON (for example a proxy refusing a large body)
    }
    if (response.status === 413) code = 'too_large';
    // Same session handling as request(): a locked or ended session shows its own screen.
    if (response.status === 423) notifyAuth('locked');
    else if (response.status === 401 && code === 'unauthenticated') notifyAuth('ended');
    throw new ApiError(response.status, code, message, null, details);
  }
  return (await response.json()) as ProjectDocument;
}

// -- chats inside a project ----------------------------------------------------------------

export const projectChats = (id: string) =>
  request<Conversation[]>('GET', `/api/chat/conversations?project_id=${encodeURIComponent(id)}`);
export const chatsOutsideProjects = () =>
  request<Conversation[]>('GET', '/api/chat/conversations?outside_projects=true');
export const moveChat = (conversationId: string, projectId: string | null) =>
  request<Conversation>('PATCH', `/api/chat/conversations/${encodeURIComponent(conversationId)}`, {
    project_id: projectId,
  });

/** A project label over the Second Brain graph: its linked notes and its own folder. */
export interface GraphProjectLabel {
  id: string;
  name: string;
  color: string;
  folder: string;
  notes: string[];
}

export const graphProjectLabels = () => request<GraphProjectLabel[]>('GET', '/api/projects/graph');
